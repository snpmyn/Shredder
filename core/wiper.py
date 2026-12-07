import os
import random
import shutil
import stat

_DANGEROUS_BASENAMES_LOWER: frozenset[str] = frozenset(
    {
        "windows",
        "system32",
        "syswow64",
        "program files",
        "program files (x86)",
        "programdata",
        "users",
        "etc",
        "bin",
        "sbin",
        "usr",
        "var",
        "dev",
        "proc",
        "sys",
        "root",
        "system",
        "applications",
        "library",
        "volumes",
    }
)

SMALL_FILE_THRESHOLD_BYTES: int = 64 * 1024


def _make_writable(path: str) -> None:
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
    except OSError:
        pass


def _handle_remove_readonly(func, path, _exc_info) -> None:
    _make_writable(path)
    try:
        func(path)
    except OSError:
        pass


def _safe_realpath(path: str) -> str:
    try:
        return os.path.realpath(path)
    except OSError:
        return os.path.abspath(path)


def _is_root_path(abs_path: str) -> bool:
    drive, tail = os.path.splitdrive(abs_path)
    if tail in ("", "/", "\\"):
        return True
    parent = os.path.dirname(abs_path)
    return parent == abs_path and not drive


def _is_dangerous_system_path(abs_path: str) -> bool:
    if _is_root_path(abs_path):
        return True

    norm = os.path.normcase(os.path.abspath(abs_path))
    parts = [p for p in norm.replace("\\", "/").split("/") if p]
    if not parts:
        return True

    if len(parts) <= 2 and parts[-1] in _DANGEROUS_BASENAMES_LOWER:
        return True

    home_dir = os.path.normcase(os.path.abspath(os.path.expanduser("~")))
    if norm == home_dir:
        return True

    return False


def _build_protected_norm(protected_files: set[str] | None) -> set[str]:
    protected_norm: set[str] = set()
    if protected_files:
        for pf in protected_files:
            if pf:
                protected_norm.add(os.path.normcase(os.path.abspath(pf)))
                protected_norm.add(os.path.normcase(_safe_realpath(pf)))
    return protected_norm


def _is_protected_path(abs_path: str, protected_norm: set[str]) -> bool:
    if not protected_norm:
        return False
    cur_norm = os.path.normcase(os.path.abspath(abs_path))
    real_norm = os.path.normcase(_safe_realpath(abs_path))
    return cur_norm in protected_norm or real_norm in protected_norm


def _has_blocked_descendant(dir_path: str, protected_norm: set[str]) -> tuple[bool, str]:
    for root, dirs, files in os.walk(dir_path):
        for name in files + dirs:
            p = os.path.join(root, name)
            if _is_protected_path(p, protected_norm):
                return True, "包含受保护的运行文件"
            if os.path.islink(p) and _is_dangerous_system_path(_safe_realpath(p)):
                return True, "包含指向受保护目录的链接"
    return False, ""


def is_safe_target(target_path: str, protected_files: set[str] | None = None) -> tuple[bool, str]:
    if not target_path:
        return False, "路径无效"

    abs_path = os.path.abspath(target_path)
    is_link = os.path.islink(abs_path)
    if not os.path.lexists(abs_path):
        return False, "目标不存在"
    if not os.path.exists(abs_path) and not is_link:
        return False, "目标不存在"

    if _is_dangerous_system_path(abs_path):
        return False, "系统或根目录受保护"

    protected_norm = _build_protected_norm(protected_files)
    if _is_protected_path(abs_path, protected_norm):
        return False, "受保护的运行文件"

    real_target = _safe_realpath(abs_path)
    if _is_dangerous_system_path(real_target):
        return False, "链接指向受保护目录"
    if is_link and real_target in protected_norm:
        return False, "链接指向受保护文件"

    if os.path.isdir(abs_path) and not is_link:
        blocked, reason = _has_blocked_descendant(abs_path, protected_norm)
        if blocked:
            return False, reason

    return True, ""


def can_delete_target(target_path: str, protected_files: set[str] | None = None) -> tuple[bool, str]:
    """拖入时前置判断是否支持删除；若不支持，返回 (False, 不可删除原因)"""
    ok, reason = is_safe_target(target_path, protected_files=protected_files)
    if not ok:
        return False, reason

    abs_path = os.path.abspath(target_path)
    parent_dir = os.path.dirname(abs_path)
    if not parent_dir or not os.path.isdir(parent_dir):
        return False, "父目录不可访问"

    if not os.access(parent_dir, os.W_OK | os.X_OK):
        return False, "父目录无删除权限"

    if os.path.islink(abs_path):
        return True, ""

    if os.path.isfile(abs_path):
        return True, ""

    if os.path.isdir(abs_path):
        if not os.access(abs_path, os.R_OK | os.W_OK | os.X_OK):
            return False, "文件夹无访问或删除权限"
        return True, ""

    return False, "不支持的目标类型"


def is_small_target(target_path: str, threshold_bytes: int = SMALL_FILE_THRESHOLD_BYTES) -> bool:
    """判断目标是否为过小文件（目录与符号链接默认不算过小单文件）"""
    if not target_path:
        return True
    abs_path = os.path.abspath(target_path)
    if os.path.islink(abs_path):
        return False
    if os.path.isfile(abs_path):
        try:
            return os.path.getsize(abs_path) < threshold_bytes
        except OSError:
            return True
    return False


def _restore_or_cleanup_renamed(renamed_path: str, original_path: str) -> None:
    if not os.path.lexists(renamed_path):
        return
    try:
        os.replace(renamed_path, original_path)
    except OSError:
        _make_writable(renamed_path)
        try:
            os.remove(renamed_path)
        except OSError:
            pass


def secure_delete_file(file_path: str, max_overwrite_bytes: int | None = None) -> bool:
    """覆写文件内容 + 随机改名 + 绕过回收站彻底删除"""
    if os.path.islink(file_path):
        _make_writable(file_path)
        try:
            os.unlink(file_path)
        except OSError:
            return False
        return not os.path.lexists(file_path)

    if not os.path.isfile(file_path):
        return False

    _make_writable(file_path)

    try:
        file_size = os.path.getsize(file_path)
        if file_size > 0:
            to_write = file_size if max_overwrite_bytes is None else min(file_size, max_overwrite_bytes)
            chunk_size = 65536
            remaining = to_write
            with open(file_path, "r+b") as f:
                while remaining > 0:
                    n = min(remaining, chunk_size)
                    f.write(os.urandom(n))
                    remaining -= n
                f.flush()
                os.fsync(f.fileno())
    except OSError:
        return False

    parent_dir = os.path.dirname(file_path)
    random_name = f".shred_{random.randbytes(8).hex()}"
    renamed_path = os.path.join(parent_dir, random_name)
    renamed_ok = False
    try:
        os.replace(file_path, renamed_path)
        renamed_ok = True
    except OSError:
        renamed_path = file_path

    try:
        os.remove(renamed_path)
        return not os.path.lexists(file_path) and not os.path.lexists(renamed_path)
    except OSError:
        if renamed_ok:
            _restore_or_cleanup_renamed(renamed_path, file_path)
        return False


def secure_delete_target(
        target_path: str,
        protected_files: set[str] | None = None,
) -> tuple[bool, str]:
    ok, reason = is_safe_target(target_path, protected_files=protected_files)
    if not ok:
        return False, reason

    abs_path = os.path.abspath(target_path)
    protected_norm = _build_protected_norm(protected_files)

    if os.path.islink(abs_path) or os.path.isfile(abs_path):
        if secure_delete_file(abs_path):
            return True, "已彻底粉碎"
        return False, "文件被占用或无权限"

    if os.path.isdir(abs_path):
        failed_files = 0
        for root, dirs, files in os.walk(abs_path, topdown=False):
            for name in files:
                p = os.path.join(root, name)
                if os.path.lexists(p):
                    if _is_protected_path(p, protected_norm):
                        failed_files += 1
                        continue
                    if os.path.islink(p) and _is_dangerous_system_path(_safe_realpath(p)):
                        failed_files += 1
                        continue
                    if not secure_delete_file(p):
                        failed_files += 1
            for name in dirs:
                d = os.path.join(root, name)
                if not os.path.lexists(d):
                    continue
                if _is_protected_path(d, protected_norm):
                    failed_files += 1
                    continue
                if os.path.islink(d) and _is_dangerous_system_path(_safe_realpath(d)):
                    failed_files += 1
                    continue
                _make_writable(d)
                try:
                    if os.path.islink(d):
                        os.unlink(d)
                    else:
                        os.rmdir(d)
                except OSError:
                    shutil.rmtree(d, onerror=_handle_remove_readonly)
                    if os.path.lexists(d):
                        failed_files += 1

        if failed_files == 0:
            _make_writable(abs_path)
            try:
                if os.path.islink(abs_path):
                    os.unlink(abs_path)
                else:
                    os.rmdir(abs_path)
            except OSError:
                shutil.rmtree(abs_path, onerror=_handle_remove_readonly)

        if not os.path.lexists(abs_path) and failed_files == 0:
            return True, "文件夹已彻底粉碎"
        if failed_files > 0:
            return False, f"部分跳过 {failed_files} 项"
        return False, "文件夹未能完全移除"

    return False, "不支持的目标类型"
