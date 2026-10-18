"""Data-residency guard and complete-history regressions; no cloud secrets required."""
from unittest import TestCase,mock
from contextlib import closing
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
import test_interns as fixture

class CloudConfigurationTests(TestCase):
    def test_vercel_without_remote_database_does_not_create_local_empty_app(self):
        with mock.patch.dict(os.environ,{'VERCEL':'1'},clear=True):
            with self.assertRaisesRegex(RuntimeError,'durable Turso'):server.connect()
            with self.assertRaisesRegex(RuntimeError,'durable Turso'):server.init()

    def test_owner_history_is_not_truncated_at_old_movement_limit(self):
        h=fixture.InternTests();h.setUp()
        try:
            with server.transaction() as c:
                c.execute("INSERT INTO products(sku,name,category,pack,unit_price,carton_price,unit_cost) VALUES ('HISTORY','History test','Engine Oil','1L',1,1,1)")
                pid=c.execute("SELECT id FROM products WHERE sku='HISTORY'").fetchone()[0]
                c.executemany('INSERT INTO stock_movements(product_id,quantity,type,reference,user_id) VALUES (?,0,?,?,1)',[(pid,'Count note','HISTORY-'+str(i)) for i in range(655)])
            response=h.owner.get('/api/state');self.assertEqual(response.status_code,200)
            self.assertEqual(len(response.json()['data']['movements']),655)
        finally:h.tearDown()
