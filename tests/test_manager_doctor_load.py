"""The diagnostics report on 30,000 rows, against a wall-clock limit (the load lane of run_parallel.py)."""
import asyncio
import sqlite3
import unittest

from test_manager_doctor import DoctorCase


class ReportLoad(DoctorCase):
    async def test_the_report_runs_in_under_three_seconds_on_30000_rows(self):
        row = self.sql("SELECT * FROM models WHERE library = 'loras' LIMIT 1")
        columns = [name for name in (column[1] for column in self.sql("PRAGMA table_info(models)")) if name != "id"]
        template = dict(zip([column[1] for column in self.sql("PRAGMA table_info(models)")], row[0]))
        rows = [[f"{self.L}/bulk/m{index}.safetensors" if name == "file_path" else template[name] for name in columns] for index in range(30_000)]
        connection = sqlite3.connect(self.db)
        connection.executemany(f"INSERT INTO models ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", rows)
        connection.commit()
        connection.close()
        started = asyncio.get_running_loop().time()
        check = await self.check_of("cache_health")
        self.assertLess(asyncio.get_running_loop().time() - started, 3)
        self.assertEqual(check["details"][0]["message"], "30000 of 30003 entries are stale")


if __name__ == "__main__":
    unittest.main()
