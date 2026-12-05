# Ghidra Jython script: Kernel module (.ko) analysis
# Finds module_init/exit, EXPORT_SYMBOL markers, file_operations structs
# Runs via: analyzeHeadless ... -postScript analyze_kernel_module.py [output.json]
# @category Analysis

import json


def find_module_init_exit():
    """Find module_init and module_exit functions."""
    fm = currentProgram.getFunctionManager()
    results = {"init": None, "exit": None}
    for func in fm.getFunctions(True):
        name = func.getName()
        if "init_module" in name or "module_init" in name:
            results["init"] = {"name": name, "address": str(func.getEntryPoint())}
        if "cleanup_module" in name or "module_exit" in name:
            results["exit"] = {"name": name, "address": str(func.getEntryPoint())}
    return results


def find_exported_symbols():
    """Find exported kernel symbols from __ksymtab/__ksymtab_gpl/__kstrtab sections and symbols."""
    from ghidra.program.model.data import StringDataInstance
    from ghidra.program.util import DefinedDataIterator

    exported = []
    seen = set()
    memory = currentProgram.getMemory()

    # 1. Inspect ELF symbol table for __ksymtab_* / __ksymtab_gpl_* / __kstrtab_* entries
    st = currentProgram.getSymbolTable()
    for sym in st.getAllSymbols(True):
        name = sym.getName()
        addr = sym.getAddress()
        block = memory.getBlock(addr)
        block_name = block.getName() if block is not None else ""

        is_ksym_symbol = (
            name.startswith("__ksymtab_")
            or name.startswith("__kstrtab_")
            or "__ksymtab" in block_name
        )
        if not is_ksym_symbol:
            continue

        clean_name = name
        for prefix in ("__ksymtab_gpl_", "__ksymtab_", "__kstrtab_"):
            if clean_name.startswith(prefix):
                clean_name = clean_name[len(prefix):]
                break

        if not clean_name or clean_name in seen:
            continue
        seen.add(clean_name)

        is_gpl = (
            "gpl" in block_name.lower()
            or name.startswith("__ksymtab_gpl_")
        )
        exported.append({
            "name": clean_name[:200],
            "address": str(addr),
            "section": block_name,
            "is_gpl": is_gpl,
        })

    # 2. Inspect defined strings inside __ksymtab_strings / __ksymtab* memory blocks
    for string_data in DefinedDataIterator.definedStrings(currentProgram):
        addr = string_data.getAddress()
        block = memory.getBlock(addr)
        block_name = block.getName() if block is not None else ""
        if "__ksymtab" not in block_name:
            continue

        val = StringDataInstance.getStringDataInstance(string_data)
        s = val.getStringValue()
        if not s or s in seen:
            continue
        seen.add(s)
        exported.append({
            "name": s[:200],
            "address": str(addr),
            "section": block_name,
            "is_gpl": "gpl" in block_name.lower(),
        })

    return exported


def find_ioctl_handlers():
    """Identify potential ioctl handler functions."""
    fm = currentProgram.getFunctionManager()
    handlers = []
    for func in fm.getFunctions(True):
        name = func.getName()
        if "ioctl" in name.lower():
            handlers.append({
                "name": name,
                "address": str(func.getEntryPoint()),
                "size": func.getBody().getNumAddresses(),
            })
    return handlers


def find_file_operations():
    """Search for file_operations struct instances."""
    st = currentProgram.getSymbolTable()
    fops = []
    for sym in st.getAllSymbols(True):
        name = sym.getName()
        if "file_operations" in name or "fops" in name.lower():
            fops.append({
                "name": name,
                "address": str(sym.getAddress()),
            })
    return fops


def get_module_info():
    """Extract MODULE_* info strings."""
    from ghidra.program.model.data import StringDataInstance
    from ghidra.program.util import DefinedDataIterator

    info = {}
    for string_data in DefinedDataIterator.definedStrings(currentProgram):
        val = StringDataInstance.getStringDataInstance(string_data)
        s = val.getStringValue()
        if not s:
            continue
        for prefix in ["license=", "author=", "description=", "version=", "alias="]:
            if s.startswith(prefix):
                key = prefix.rstrip("=")
                info[key] = s[len(prefix):]
    return info


def write_output(result):
    """Write JSON result to script arg path or stdout markers."""
    args = getScriptArgs()
    payload = json.dumps(result, indent=2)
    if args and len(args) > 0 and args[0]:
        with open(args[0], "w") as f:
            f.write(payload)
            f.write("\n")
    else:
        print("===GHIDRA_JSON_BEGIN===")
        print(payload)
        print("===GHIDRA_JSON_END===")


def main():
    init_exit = find_module_init_exit()
    result = {
        "binary": currentProgram.getName(),
        "type": "kernel_module",
        "module_init": init_exit["init"],
        "module_exit": init_exit["exit"],
        "exported_symbols": find_exported_symbols(),
        "ioctl_handlers": find_ioctl_handlers(),
        "file_operations": find_file_operations(),
        "module_info": get_module_info(),
    }
    write_output(result)


main()
