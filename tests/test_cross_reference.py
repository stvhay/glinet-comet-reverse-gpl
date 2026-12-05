"""Tests for scripts/cross_reference.py."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).parent.parent))

from cross_reference import (
    CrossReferenceAnalysis,
    ModifiedFunction,
    VendorModule,
    _detect_upstream_version,
    build_upstream_index,
    classify_function,
    find_function_in_upstream,
    parse_and_classify,
)


class TestModifiedFunction:
    """Test ModifiedFunction dataclass."""

    def test_creation(self) -> None:
        mf = ModifiedFunction(
            name="test_func",
            binary="test.ko",
            upstream_file="drivers/test/test.c",
            classification="modified",
        )
        assert mf.name == "test_func"
        assert mf.classification == "modified"

    def test_to_dict(self) -> None:
        mf = ModifiedFunction(
            name="test_func",
            binary="test.ko",
            upstream_file="drivers/test/test.c",
            classification="vendor_added",
        )
        d = mf.to_dict()
        assert d["classification"] == "vendor_added"


class TestVendorModule:
    """Test VendorModule dataclass."""

    def test_creation(self) -> None:
        vm = VendorModule(
            name="vendor_driver.ko",
            function_count=10,
            gpl_symbols_used=["printk", "kmalloc"],
        )
        assert vm.name == "vendor_driver.ko"
        assert len(vm.gpl_symbols_used) == 2


class TestCrossReferenceAnalysis:
    """Test CrossReferenceAnalysis dataclass."""

    def test_defaults(self) -> None:
        analysis = CrossReferenceAnalysis(
            upstream_kernel_version="4.19.111",
            upstream_uboot_version="2017.09",
        )
        assert analysis.total_functions_analyzed == 0
        assert analysis.unmodified_count == 0
        assert analysis.vendor_added_count == 0


class TestFindFunctionInUpstream:
    """Test finding function definitions in upstream source."""

    def test_find_existing_function(self, tmp_path: Path) -> None:
        # Create a mock upstream source tree
        driver_dir = tmp_path / "drivers" / "test"
        driver_dir.mkdir(parents=True)
        (driver_dir / "test.c").write_text(
            "static int test_init(struct platform_device *pdev)\n{\n    return 0;\n}\n"
        )
        result = find_function_in_upstream("test_init", tmp_path)
        assert result is not None
        assert "drivers/test/test.c" in result

    def test_function_not_found(self, tmp_path: Path) -> None:
        driver_dir = tmp_path / "drivers"
        driver_dir.mkdir(parents=True)
        (driver_dir / "empty.c").write_text("/* empty */\n")
        result = find_function_in_upstream("nonexistent_func", tmp_path)
        assert result is None

    def test_skips_non_c_files(self, tmp_path: Path) -> None:
        (tmp_path / "readme.txt").write_text("test_init is mentioned here\n")
        result = find_function_in_upstream("test_init", tmp_path)
        assert result is None

    def test_ignores_calls_and_forward_declarations(self, tmp_path: Path) -> None:
        (tmp_path / "caller.c").write_text(
            "extern int declared_only(int x);\n"
            "static void wrapper(void)\n{\n"
            "    if (called_only(1)) {\n"
            "        declared_only(2);\n"
            "    }\n"
            "}\n"
        )
        idx = build_upstream_index(tmp_path)
        assert "wrapper" in idx.functions
        assert "declared_only" not in idx.functions
        assert "called_only" not in idx.functions
        assert "if" not in idx.functions

    def test_indexes_multiline_definition_and_uboot_cmd(self, tmp_path: Path) -> None:
        (tmp_path / "cmd_custom.c").write_text(
            "static int\nmulti_line_fn(int a,\n              int b)\n{\n    return a + b;\n}\n"
            'U_BOOT_CMD(bootm, 2, 1, do_bootm, "boot", "");\n'
        )
        idx = build_upstream_index(tmp_path)
        assert idx.functions.get("multi_line_fn") == "cmd_custom.c"
        assert idx.functions.get("do_bootm") == "cmd_custom.c"
        assert "cmd_custom" in idx.source_stems


class TestDetectUpstreamVersion:
    """Test upstream version detection."""

    def test_unavailable_when_none(self) -> None:
        assert _detect_upstream_version(None) == "unavailable"

    def test_from_makefile(self, tmp_path: Path) -> None:
        (tmp_path / "Makefile").write_text("VERSION = 4\nPATCHLEVEL = 19\nSUBLEVEL = 111\n")
        assert _detect_upstream_version(tmp_path) == "4.19.111"


class TestClassifyFunction:
    """Test function classification logic."""

    def test_upstream_match(self) -> None:
        result = classify_function("test_init", "drivers/test/test.c")
        assert result == "upstream_match"

    def test_vendor_added(self) -> None:
        result = classify_function("vendor_custom_func", None)
        assert result == "vendor_added"


class TestParseAndClassify:
    """Test the full parse-and-classify pipeline."""

    def test_with_kernel_module(self, tmp_path: Path) -> None:
        # Set up mock Ghidra results
        ghidra_dir = tmp_path / "ghidra"
        ghidra_dir.mkdir()
        ko_data = {
            "binary": "test_driver.ko",
            "type": "kernel_module",
            "module_init": {"name": "test_init", "address": "0x1000"},
            "module_exit": {"name": "test_exit", "address": "0x2000"},
            "exported_symbols": [
                {"name": "test_func", "address": "0x3000", "is_gpl": False},
            ],
            "ioctl_handlers": [],
            "file_operations": [],
            "module_info": {},
        }
        (ghidra_dir / "ko_test_driver.json").write_text(json.dumps(ko_data))

        generic_data = {
            "binary": "test_driver.ko",
            "function_count": 5,
            "functions": [
                {
                    "name": "test_init",
                    "address": "0x1000",
                    "size": 100,
                    "is_external": False,
                    "is_thunk": False,
                },
                {
                    "name": "test_func",
                    "address": "0x3000",
                    "size": 50,
                    "is_external": False,
                    "is_thunk": False,
                },
                {
                    "name": "vendor_helper",
                    "address": "0x4000",
                    "size": 30,
                    "is_external": False,
                    "is_thunk": False,
                },
            ],
            "symbols": [],
            "imports": [],
            "exports": [],
            "gpl_strings": [],
        }
        (ghidra_dir / "generic_test_driver.json").write_text(json.dumps(generic_data))

        # Set up mock upstream
        upstream_dir = tmp_path / "upstream"
        kernel_dir = upstream_dir / "linux" / "drivers" / "test"
        kernel_dir.mkdir(parents=True)
        (kernel_dir / "test.c").write_text(
            "static int test_init(struct platform_device *pdev) { return 0; }\n"
            "int test_func(void) { return 42; }\n"
        )

        analysis = CrossReferenceAnalysis(
            upstream_kernel_version="4.19.111",
            upstream_uboot_version="2017.09",
        )
        parse_and_classify(ghidra_dir, upstream_dir / "linux", None, analysis)

        assert analysis.total_functions_analyzed == 3
        # test_init and test_func found upstream, vendor_helper not
        assert analysis.unmodified_count == 2
        assert analysis.vendor_added_count == 1
        # Module has upstream matches, so it is not classified as vendor-only
        assert analysis.vendor_modules == []

    def test_missing_kernel_upstream_skips_classification(self, tmp_path: Path) -> None:
        ghidra_dir = tmp_path / "ghidra"
        ghidra_dir.mkdir()
        (ghidra_dir / "ko_bcmdhd.json").write_text(
            json.dumps(
                {
                    "binary": "bcmdhd.ko",
                    "module_init": {"name": "dhd_module_init", "address": "0x1000"},
                    "module_exit": None,
                    "exported_symbols": [],
                }
            )
        )

        analysis = CrossReferenceAnalysis()
        parse_and_classify(ghidra_dir, None, None, analysis)

        assert analysis.total_functions_analyzed == 0
        assert analysis.vendor_added_count == 0
        assert analysis.vendor_modules == []

    def test_vendor_only_module_recorded(self, tmp_path: Path) -> None:
        ghidra_dir = tmp_path / "ghidra"
        ghidra_dir.mkdir()
        (ghidra_dir / "ko_gl_custom.json").write_text(
            json.dumps(
                {
                    "binary": "gl_custom.ko",
                    "module_init": {"name": "gl_custom_init", "address": "0x1000"},
                    "module_exit": None,
                    "exported_symbols": [{"name": "gl_sym", "is_gpl": True}],
                }
            )
        )
        upstream = tmp_path / "linux"
        upstream.mkdir()
        (upstream / "other.c").write_text("int unrelated(void) { return 0; }\n")

        analysis = CrossReferenceAnalysis()
        parse_and_classify(ghidra_dir, upstream, None, analysis)

        assert analysis.total_functions_analyzed == 1
        assert analysis.vendor_added_count == 1
        assert len(analysis.vendor_modules) == 1
        assert analysis.vendor_modules[0].name == "gl_custom.ko"
        assert analysis.vendor_modules[0].gpl_symbols_used == ["gl_sym"]
