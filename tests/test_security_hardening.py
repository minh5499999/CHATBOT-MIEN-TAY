"""Security regressions using disposable accounts and files only."""
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from backend.chatbot import co_so_du_lieu as db
from backend.chatbot import tai_khoan_dich_vu as tk
from backend.chatbot.an_toan_tep import an_toan_csv, ghi_atomic, ghi_nhom_atomic

ROOT=Path(__file__).resolve().parents[1]
PASSWORD='TemporaryTest123!'


class SecurityHardeningTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name)
        for name,value in (('FILE_DB',self.folder/'accounts.sqlite3'),('BACKEND','sqlite')):
            p=patch.object(db,name,value)
            p.start()
            self.addCleanup(p.stop)

    def create(self,name='tester'):
        self.assertTrue(tk.dang_ky(name,'Test',PASSWORD)[0])
        return name

    def test_password_salts_and_hashed_tokens(self):
        self.create('alice'); self.create('bravo')
        token=tk.tao_phien('alice')
        with db.ket_noi() as con:
            rows=con.execute('SELECT muoi,bam FROM nguoi_dung ORDER BY ten_dang_nhap').fetchall()
            self.assertNotEqual(rows[0]['muoi'],rows[1]['muoi'])
            self.assertNotEqual(rows[0]['bam'],rows[1]['bam'])
            saved=con.execute('SELECT bam_ma FROM phien').fetchone()[0]
            self.assertEqual(saved,hashlib.sha256(token.encode()).hexdigest())
        self.assertEqual(tk.nguoi_dung_theo_phien(token)['ten_dang_nhap'],'alice')
        for value in ('x'*129,"';alert(1)//",None):
            self.assertIsNone(tk.nguoi_dung_theo_phien(value))
        tk.xoa_phien(token)
        self.assertIsNone(tk.nguoi_dung_theo_phien(token))

    def test_lock_persists_blocks_correct_password_and_expires(self):
        self.create()
        from datetime import datetime as real_dt

        class FakeDT:
            current = real_dt(2026, 1, 1, 12, 0, 0)
            @classmethod
            def now(cls):
                return cls.current
            @staticmethod
            def fromisoformat(s):
                return real_dt.fromisoformat(s)

        with patch.object(tk, 'datetime', FakeDT):
            for _ in range(5):
                self.assertIsNone(tk.dang_nhap('tester', 'wrong'))
            self.assertGreater(tk.kiem_tra_khoa_dang_nhap('tester'), 0)
            self.assertLessEqual(tk.kiem_tra_khoa_dang_nhap('tester'), 900)
            self.assertIsNone(tk.dang_nhap('tester', PASSWORD))
        # A new database connection sees the same lock.
        with db.ket_noi() as con:
            self.assertEqual(con.execute('SELECT so_lan FROM gioi_han_dang_nhap WHERE khoa=?', ('tester',)).fetchone()[0], 5)
        FakeDT.current = real_dt(2026, 1, 1, 12, 15, 2)
        with patch.object(tk, 'datetime', FakeDT):
            self.assertIsNotNone(tk.dang_nhap('tester', PASSWORD))

    def test_concurrent_failed_logins_do_not_lose_counts(self):
        self.create()
        with ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(list(pool.map(lambda _:tk.dang_nhap('tester','wrong'),range(5))),[None]*5)
        self.assertGreater(tk.kiem_tra_khoa_dang_nhap('tester'),0)

    def test_unknown_login_and_sql_injection(self):
        self.create()
        for _ in range(5):
            self.assertIsNone(tk.dang_nhap("' OR 1=1 --",PASSWORD))
        self.assertGreater(tk.kiem_tra_khoa_dang_nhap("' OR 1=1 --"),0)
        self.assertIsNotNone(tk.doc_ho_so('tester'))

    def test_reset_unlocks_and_revokes_sessions(self):
        self.create('admin_ok'); self.create()
        tk.khoi_tao_admin_cuc_bo('admin_ok')
        token=tk.tao_phien('tester')
        for _ in range(5): tk.dang_nhap('tester','wrong')
        with self.assertRaises(PermissionError):
            tk.admin_dat_lai_mat_khau('tester','admin_ok',PASSWORD)
        self.assertTrue(tk.admin_dat_lai_mat_khau('admin_ok','tester',PASSWORD+'new')[0])
        self.assertEqual(tk.kiem_tra_khoa_dang_nhap('tester'),0)
        self.assertIsNone(tk.nguoi_dung_theo_phien(token))
        self.assertIsNotNone(tk.dang_nhap('tester',PASSWORD+'new'))

    def test_signup_limit_and_expiration(self):
        from datetime import datetime as real_dt

        class FakeDT:
            current = real_dt(2026, 1, 1, 12, 0, 0)
            @classmethod
            def now(cls):
                return cls.current
            @staticmethod
            def fromisoformat(s):
                return real_dt.fromisoformat(s)

        with patch.object(tk, 'MAX_SIGNUP_ATTEMPTS', 2), patch.object(tk, 'datetime', FakeDT):
            self.create('first'); self.create('second')
            self.assertFalse(tk.dang_ky('third', 'Test', PASSWORD)[0])
        FakeDT.current = real_dt(2026, 1, 1, 13, 0, 2)
        with patch.object(tk, 'MAX_SIGNUP_ATTEMPTS', 2), patch.object(tk, 'datetime', FakeDT):
            self.create('third')
        self.assertFalse(tk.dang_ky('longname', 'x' * 101, PASSWORD)[0])

    def test_chat_cap_and_owner_isolation(self):
        self.create('alice'); self.create('bravo')
        messages=[{'vai':'user','noi_dung':str(i)} for i in range(210)]
        chat=tk.luu_cuoc_tro_chuyen('alice',None,messages)
        saved=tk.danh_sach_cuoc_tro_chuyen('alice')[0]
        self.assertEqual(len(saved['tin_nhan']),200)
        self.assertEqual(saved['tin_nhan'][0]['noi_dung'],'10')
        tk.xoa_cuoc_tro_chuyen('bravo',chat)
        self.assertEqual(tk.danh_sach_cuoc_tro_chuyen('bravo'),[])
        self.assertEqual(len(tk.danh_sach_cuoc_tro_chuyen('alice')),1)

    def test_csv_injection_and_atomic_failure(self):
        for cell in ('=1+1','+1','-1','@SUM(A1)','  =1','\t=1','\n=1'):
            self.assertTrue(an_toan_csv(cell).startswith("'"))
        self.assertEqual(an_toan_csv('canh chua'),'canh chua')
        path=self.folder/'data.txt'; path.write_text('old')
        with patch('backend.chatbot.an_toan_tep.os.replace',side_effect=OSError('disk failure')):
            with self.assertRaises(OSError): ghi_atomic(path,'new')
        self.assertEqual(path.read_text(),'old')
        self.assertEqual(list(self.folder.glob('*.tmp')),[])

    def test_group_write_rolls_back_completed_files(self):
        first=self.folder/'first'; second=self.folder/'second'
        first.write_bytes(b'old1'); second.write_bytes(b'old2')
        import backend.chatbot.an_toan_tep as files
        original=files.ghi_atomic
        def fail_second(path,data):
            if path==second and data==b'new2': raise OSError('disk full')
            return original(path,data)
        with patch.object(files,'ghi_atomic',side_effect=fail_second):
            with self.assertRaises(OSError): ghi_nhom_atomic({first:b'new1',second:b'new2'})
        self.assertEqual(first.read_bytes(),b'old1')
        self.assertEqual(second.read_bytes(),b'old2')

    def test_mysql_cursor_is_closed_and_bound_parameters_are_separate(self):
        from backend.chatbot.co_so_du_lieu_mysql import KetNoi
        cursor=MagicMock()
        cursor.description=[('name',)]
        cursor.fetchall.return_value=[{'name':'Test'}]
        con=MagicMock(); con.cursor.return_value=cursor
        result=KetNoi(con).execute('SELECT ? AS name',("x' OR 1=1 --",))
        cursor.execute.assert_called_once_with('SELECT %s AS name',("x' OR 1=1 --",))
        cursor.close.assert_called_once()
        self.assertEqual(result.fetchone()['name'],'Test')
        self.assertIsNone(result.fetchone())

    def test_mysql_migration_precedes_transaction_and_exception_rolls_back(self):
        from backend.chatbot import co_so_du_lieu_mysql as mysql
        con=MagicMock()
        events=[]
        adapter=MagicMock()
        adapter.execute.return_value.fetchone.return_value={0:1}
        adapter.execute.side_effect=lambda sql,*args: (events.append(sql) or adapter.execute.return_value)
        con.begin.side_effect=lambda:events.append('BEGIN')
        with patch.object(mysql,'cau_hinh',return_value={'database':'temporary_fixture'}),patch.object(mysql.pymysql,'connect',return_value=con),patch.object(mysql,'KetNoi',return_value=adapter):
            with self.assertRaisesRegex(RuntimeError,'test rollback'):
                with mysql.ket_noi(ghi=True): raise RuntimeError('test rollback')
        begin_idx=events.index('BEGIN')
        self.assertTrue(any('GET_LOCK' in sql for sql in events[:begin_idx]))
        self.assertFalse(any('CREATE TABLE' in sql for sql in events))
        con.rollback.assert_called_once()
        con.close.assert_called_once()
        self.assertTrue(any('RELEASE_LOCK' in sql for sql in events))

    def test_frontend_cookie_and_admin_guards(self):
        source=(ROOT/'frontend/app.py').read_text(encoding='utf-8')
        self.assertNotIn('st.query_params["phien"] =',source)
        self.assertNotIn('st.query_params.get("phien")',source)
        self.assertIn('SameSite=Lax',source)
        self.assertIn("window.parent.location.protocol === 'https:'",source)
        for name in ('mon_an_admin','dinh_duong_admin','kiem_thu_admin','cai_dat_admin','quy_tac_admin','chatbot_admin','tu_khoa_admin','y_dinh_admin'):
            self.assertIn('tai_khoan.la_admin(actor)',(ROOT/f'frontend/{name}.py').read_text(encoding='utf-8'))

    def test_staging_uses_current_security_without_changing_policy(self):
        code="""
import os, sys
from pathlib import Path
root=Path.cwd()
stage=root/'staging/release_candidate_20261123_excel_calo'
os.environ['CHATBOT_STAGING_BUILD']=str(stage)
app_src=(root/'app.py').read_text(encoding='utf-8')
exec(app_src.split('runpy.run_path',1)[0],{'__file__':str(root/'app.py')})
from backend.chatbot import tai_khoan_dich_vu, co_so_du_lieu, knowledge_policy, request_resolution
assert Path(tai_khoan_dich_vu.__file__).resolve()==stage/'code/backend/chatbot/tai_khoan_dich_vu.py'
assert Path(co_so_du_lieu.__file__).resolve()==stage/'code/backend/chatbot/co_so_du_lieu.py'
assert Path(knowledge_policy.__file__).resolve()==stage/'code/backend/chatbot/knowledge_policy.py'
assert Path(request_resolution.__file__).resolve()==stage/'code/backend/chatbot/request_resolution.py'
assert tai_khoan_dich_vu.MAX_LOGIN_ATTEMPTS==5
"""
        result=subprocess.run([sys.executable,'-B','-c',code],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_self_learning_rejects_non_admin_and_external_path(self):
        from backend.chatbot import tu_hoc
        self.create('admin_ok'); self.create()
        tk.khoi_tao_admin_cuc_bo('admin_ok')
        with patch.dict('os.environ',{'CHATBOT_STAGING_BUILD':''}):
            with self.assertRaises(PermissionError):
                tu_hoc.them_cau_hoi_moi('Question','Answer',actor='tester',kiem_tra_quyen=True)
            for path in (str(self.folder),'kho_vector/../../outside'):
                with self.assertRaises(ValueError):
                    tu_hoc.them_cau_hoi_moi('Question','Answer',actor='admin_ok',kho_rel=path)


if __name__=='__main__': unittest.main()
