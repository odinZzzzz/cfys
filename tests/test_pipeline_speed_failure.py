"""Offline regression: failed speed probes must never replace usable results."""

import contextlib
import io
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import main
from src.config import load_config
from src.models import Node, SpeedResult, TcpResult


class SpeedPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        config_path = path / "fixture.toml"
        config_path.write_text(
            '[app]\nINPUT_FILE = "ips.txt"\n'
            '[output]\nFULL_FILE = "full_ips.txt"\n'
            'BEST_FILE = "best_ips.txt"\nEXTRA_FILE = "extra.txt"\n'
            '[regions]\nLIST = ["HK"]\nMAX_PER_REGION = 5\n',
            encoding="utf-8",
        )
        self.cfg = replace(
            load_config(config_path),
            input_file=path / "ips.txt",
            full_output_file=path / "full_ips.txt",
            best_output_file=path / "best_ips.txt",
            extra_file=path / "extra.txt",
        )
        self.paths = [
            self.cfg.input_file,
            self.cfg.full_output_file,
            self.cfg.best_output_file,
        ]
        self.originals = [b"previous input\n", b"previous full\n", b"previous best\n"]
        for file, original in zip(self.paths, self.originals):
            file.write_bytes(original)
        self.nodes = [Node(f"192.0.2.{i}", 443, "HK") for i in range(1, 8)]
        self.tcp_results = [
            TcpResult(node=node, latency_ms=10.0 + i)
            for i, node in enumerate(self.nodes)
        ]

    def _speed_results(self, speeds):
        return [
            SpeedResult(
                node=tcp.node, latency_ms=tcp.latency_ms,
                speed_mbps=speed, is_fast=speed >= self.cfg.min_speed_mbps,
            )
            for tcp, speed in zip(self.tcp_results, speeds)
        ]

    async def _run(self, speeds):
        with (
            patch.object(main, "load_config", return_value=self.cfg),
            patch.object(main, "fetch_all_sources", return_value=self.nodes),
            patch.object(main, "run_tcp_tests", new=AsyncMock(return_value=self.tcp_results)),
            patch.object(main, "discover_regions", new=AsyncMock(return_value=self.tcp_results)),
            patch.object(main, "run_speed_tests", new=AsyncMock(return_value=self._speed_results(speeds))),
            patch.object(main, "push_kv", return_value=0) as push_kv,
            patch.object(main, "push_dns_records", return_value=0) as push_dns,
            patch.object(main, "push_github", return_value=0) as push_github,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            status = await main.run()
        return status, [push_kv, push_dns, push_github]

    async def _assert_no_publication(self, speeds):
        status, pushes = await self._run(speeds)
        self.assertEqual(status, 1)
        for file, original in zip(self.paths, self.originals):
            self.assertEqual(file.read_bytes(), original, file.name)
        for push in pushes:
            push.assert_not_called()

    async def test_all_zero_speeds_preserve_previous_results(self):
        await self._assert_no_publication([0.0, 0.0])

    async def test_empty_speed_batch_preserves_previous_results(self):
        await self._assert_no_publication([])

    async def test_nonfinite_or_negative_batch_preserves_previous_results(self):
        await self._assert_no_publication([math.nan, math.inf, -math.inf, -1.0])

    async def test_mixed_zero_and_positive_speeds_keep_existing_output(self):
        status, pushes = await self._run([0.0, 12.5])
        self.assertEqual(status, 0)
        for file in [self.cfg.full_output_file, self.cfg.best_output_file]:
            content = file.read_text(encoding="utf-8")
            self.assertIn(self.nodes[0].raw, content)
            self.assertIn(self.nodes[1].raw, content)
        for push in pushes:
            push.assert_called_once_with(self.cfg)

    async def test_failed_first_run_does_not_create_result_files(self):
        self.cfg.full_output_file.unlink()
        self.cfg.best_output_file.unlink()
        status, pushes = await self._run([0.0])
        self.assertEqual(status, 1)
        self.assertFalse(self.cfg.full_output_file.exists())
        self.assertFalse(self.cfg.best_output_file.exists())
        self.assertEqual(self.cfg.input_file.read_bytes(), self.originals[0])
        for push in pushes:
            push.assert_not_called()

    async def test_positive_below_fast_threshold_still_participates(self):
        status, pushes = await self._run([1.0])
        self.assertEqual(status, 0)
        self.assertIn(
            self.nodes[0].raw,
            self.cfg.best_output_file.read_text(encoding="utf-8"),
        )
        self.assertEqual(self.cfg.input_file.read_bytes(), self.originals[0])
        for push in pushes:
            push.assert_called_once_with(self.cfg)


if __name__ == "__main__":
    unittest.main()
