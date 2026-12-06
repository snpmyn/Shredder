import os
import random
import shutil
import stat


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


def is_safe_target(target_path: str, protected_files: set[str] | None = None) -> tuple[bool, str]:
    abs_path = os.path.abspath(target_path)
    if not os.path.exists(abs_path) and not os.path.islink(abs_path):
        return False, "目标不存在"

    if protected_files:
        for pf in protected_files:
            if pf and os.path.abspath(pf) == abs_path:
                return False, "受保护的运行文件"

    return True, ""


def secure_delete_file(file_path: str, max_overwrite_bytes: int = 16 * 1024 * 1024) -> None:
    """覆写文件内容 + 随机改名 + 彻底删除（绕过回收站）"""
    if os.path.islink(file_path):
        _make_writable(file_path)
        os.unlink(file_path)
        return

    if not os.path.isfile(file_path):
        return

    _make_writable(file_path)

    try:
        file_size = os.path.getsize(file_path)
        if file_size > 0:
            to_write = min(file_size, max_overwrite_bytes)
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
        pass

    parent_dir = os.path.dirname(file_path)
    random_name = f".shred_{random.randbytes(8).hex()}"
    renamed_path = os.path.join(parent_dir, random_name)
    try:
        os.replace(file_path, renamed_path)
        os.remove(renamed_path)
    except OSError:
        try:
            os.remove(file_path)
        except OSError:
            pass


def secure_delete_target(
        target_path: str,
        protected_files: set[str] | None = None,
) -> tuple[bool, str]:
    ok, reason = is_safe_target(target_path, protected_files=protected_files)
    if not ok:
        return False, reason

    abs_path = os.path.abspath(target_path)

    if os.path.islink(abs_path) or os.path.isfile(abs_path):
        secure_delete_file(abs_path)
        return True, "已彻底粉碎"

    if os.path.isdir(abs_path):
        for root, dirs, files in os.walk(abs_path, topdown=False):
            for name in files:
                p = os.path.join(root, name)
                if os.path.exists(p) or os.path.islink(p):
                    secure_delete_file(p)
            for name in dirs:
                d = os.path.join(root, name)
                _make_writable(d)
                try:
                    os.rmdir(d)
                except OSError:
                    shutil.rmtree(d, onerror=_handle_remove_readonly)

        _make_writable(abs_path)
        try:
            os.rmdir(abs_path)
        except OSError:
            shutil.rmtree(abs_path, onerror=_handle_remove_readonly)
        return True, "文件夹已彻底粉碎"

    return False, "不支持的目标类型"
