/*
 * Native Win64 single-file executable stub for RealSense Dataset Collector.
 *
 * Features:
 *   1. Self-extracting cached runtime (%LOCALAPPDATA%\RealSenseCollector\runtime-<hash>)
 *      using streaming miniz ZIP64 reader directly from the appended PE payload.
 *   2. Native Win32 COM IFileOpenDialog folder picker (`--pick-directory <dir>`)
 *      so folder selection works cleanly on Windows without Tcl/Tk.
 *   3. Isolated embedded CPython 3.12 execution (`python.exe -s -E`) immune to
 *      conflicting Python/Anaconda installations on the target Windows machine.
 *   4. Win32 Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) ensuring zero
 *      orphan server processes if the launcher is terminated.
 */

#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN

#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

#include "miniz.h"

#define RSC_MAGIC "RSCEXE01"
#define PATH_CAP 32768

#pragma pack(push, 1)
typedef struct {
    char     magic[8];
    uint64_t payload_offset;
    uint64_t payload_size;
    uint64_t build_hash;
} RscFooter;
#pragma pack(pop)

typedef struct {
    HANDLE   hFile;
    uint64_t base_offset;
} WinFileSlice;

static size_t slice_read_func(void *pOpaque, mz_uint64 file_ofs, void *pBuf, size_t n) {
    WinFileSlice *s = (WinFileSlice *)pOpaque;
    LARGE_INTEGER pos;
    pos.QuadPart = (LONGLONG)(s->base_offset + file_ofs);
    if (!SetFilePointerEx(s->hFile, pos, NULL, FILE_BEGIN)) {
        return 0;
    }
    DWORD want = (n > 0x7fffffffU) ? 0x7fffffffU : (DWORD)n;
    DWORD got = 0;
    if (!ReadFile(s->hFile, pBuf, want, &got, NULL)) {
        return 0;
    }
    return (size_t)got;
}

static size_t file_write_cb(void *pOpaque, mz_uint64 file_ofs, const void *pBuf, size_t n) {
    (void)file_ofs;
    HANDLE hOut = (HANDLE)pOpaque;
    const uint8_t *ptr = (const uint8_t *)pBuf;
    size_t remaining = n;
    while (remaining > 0) {
        DWORD chunk = (remaining > 0x4000000U) ? 0x4000000U : (DWORD)remaining;
        DWORD written = 0;
        if (!WriteFile(hOut, ptr, chunk, &written, NULL) || written == 0) {
            return 0;
        }
        ptr += written;
        remaining -= written;
    }
    return n;
}

static BOOL ensure_dir_tree_w(const wchar_t *dir_path) {
    wchar_t tmp[4096];
    size_t len = wcslen(dir_path);
    if (len == 0 || len >= 4095) return FALSE;
    wcscpy(tmp, dir_path);

    for (size_t i = 0; i < len; i++) {
        if (tmp[i] == L'/') tmp[i] = L'\\';
    }
    while (len > 3 && tmp[len - 1] == L'\\') {
        tmp[--len] = L'\0';
    }

    for (size_t i = 3; i < len; i++) {
        if (tmp[i] == L'\\') {
            tmp[i] = L'\0';
            CreateDirectoryW(tmp, NULL);
            tmp[i] = L'\\';
        }
    }
    if (!CreateDirectoryW(tmp, NULL)) {
        DWORD err = GetLastError();
        if (err != ERROR_ALREADY_EXISTS) return FALSE;
    }
    return TRUE;
}

static BOOL ensure_parent_dir_w(const wchar_t *file_path) {
    wchar_t parent[4096];
    size_t len = wcslen(file_path);
    if (len >= 4095) return FALSE;
    wcscpy(parent, file_path);
    wchar_t *slash = wcsrchr(parent, L'\\');
    if (!slash) slash = wcsrchr(parent, L'/');
    if (!slash) return TRUE;
    *slash = L'\0';
    return ensure_dir_tree_w(parent);
}

static void delete_tree_w(const wchar_t *dir_path) {
    wchar_t pattern[4096];
    _snwprintf(pattern, 4095, L"%ls\\*", dir_path);
    pattern[4095] = L'\0';

    WIN32_FIND_DATAW fd;
    HANDLE hFind = FindFirstFileW(pattern, &fd);
    if (hFind == INVALID_HANDLE_VALUE) return;

    do {
        if (wcscmp(fd.cFileName, L".") == 0 || wcscmp(fd.cFileName, L"..") == 0) continue;
        wchar_t child[4096];
        _snwprintf(child, 4095, L"%ls\\%ls", dir_path, fd.cFileName);
        child[4095] = L'\0';
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_READONLY) {
            SetFileAttributesW(child, fd.dwFileAttributes & ~FILE_ATTRIBUTE_READONLY);
        }
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            delete_tree_w(child);
            RemoveDirectoryW(child);
        } else {
            DeleteFileW(child);
        }
    } while (FindNextFileW(hFind, &fd));
    FindClose(hFind);
    RemoveDirectoryW(dir_path);
}

static void cleanup_old_runtimes(const wchar_t *app_root, const wchar_t *keep_folder_name) {
    wchar_t pattern[4096];
    _snwprintf(pattern, 4095, L"%ls\\runtime-*", app_root);
    pattern[4095] = L'\0';

    WIN32_FIND_DATAW fd;
    HANDLE hFind = FindFirstFileW(pattern, &fd);
    if (hFind == INVALID_HANDLE_VALUE) return;
    do {
        if ((fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) &&
            _wcsicmp(fd.cFileName, keep_folder_name) != 0) {
            wchar_t old_dir[4096];
            _snwprintf(old_dir, 4095, L"%ls\\%ls", app_root, fd.cFileName);
            old_dir[4095] = L'\0';
            delete_tree_w(old_dir);
        }
    } while (FindNextFileW(hFind, &fd));
    FindClose(hFind);
}

static int run_native_folder_picker(const wchar_t *initial_dir) {
    HRESULT hr = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    BOOL co_init = SUCCEEDED(hr);

    IFileOpenDialog *pDlg = NULL;
    hr = CoCreateInstance(&CLSID_FileOpenDialog, NULL, CLSCTX_INPROC_SERVER,
                          &IID_IFileOpenDialog, (void **)&pDlg);
    if (FAILED(hr) || !pDlg) {
        if (co_init) CoUninitialize();
        return 2;
    }

    DWORD opts = 0;
    if (SUCCEEDED(IFileOpenDialog_GetOptions(pDlg, &opts))) {
        IFileOpenDialog_SetOptions(pDlg, opts | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_NOCHANGEDIR);
    }
    IFileOpenDialog_SetTitle(pDlg, L"Choose destination folder");

    if (initial_dir && initial_dir[0] != L'\0') {
        IShellItem *pFolder = NULL;
        if (SUCCEEDED(SHCreateItemFromParsingName(initial_dir, NULL, &IID_IShellItem, (void **)&pFolder)) && pFolder) {
            IFileOpenDialog_SetFolder(pDlg, pFolder);
            IShellItem_Release(pFolder);
        }
    }

    hr = IFileOpenDialog_Show(pDlg, GetForegroundWindow());
    int exit_code = 1;
    if (SUCCEEDED(hr)) {
        IShellItem *pItem = NULL;
        if (SUCCEEDED(IFileOpenDialog_GetResult(pDlg, &pItem)) && pItem) {
            PWSTR pszPath = NULL;
            if (SUCCEEDED(IShellItem_GetDisplayName(pItem, SIGDN_FILESYSPATH, &pszPath)) && pszPath) {
                int utf8_len = WideCharToMultiByte(CP_UTF8, 0, pszPath, -1, NULL, 0, NULL, NULL);
                if (utf8_len > 1) {
                    char *utf8 = (char *)malloc((size_t)utf8_len);
                    if (utf8) {
                        WideCharToMultiByte(CP_UTF8, 0, pszPath, -1, utf8, utf8_len, NULL, NULL);
                        fputs(utf8, stdout);
                        fflush(stdout);
                        free(utf8);
                        exit_code = 0;
                    }
                }
                CoTaskMemFree(pszPath);
            }
            IShellItem_Release(pItem);
        }
    }

    IFileOpenDialog_Release(pDlg);
    if (co_init) CoUninitialize();
    return exit_code;
}

static BOOL contains_unsafe_relpath(const wchar_t *rel) {
    if (rel[0] == L'\\' || rel[0] == L'/' || wcschr(rel, L':') != NULL) return TRUE;
    const wchar_t *p = rel;
    while (*p) {
        if (p[0] == L'.' && p[1] == L'.' && (p[2] == L'\\' || p[2] == L'/' || p[2] == L'\0')) {
            return TRUE;
        }
        while (*p && *p != L'\\' && *p != L'/') p++;
        while (*p == L'\\' || *p == L'/') p++;
    }
    return FALSE;
}

static BOOL extract_payload(HANDLE hExe, const RscFooter *footer, const wchar_t *target_dir) {
    if (!ensure_dir_tree_w(target_dir)) {
        fwprintf(stderr, L"[ERROR] Cannot create runtime directory: %ls\n", target_dir);
        return FALSE;
    }

    WinFileSlice slice;
    slice.hFile = hExe;
    slice.base_offset = footer->payload_offset;

    mz_zip_archive zip;
    memset(&zip, 0, sizeof(zip));
    zip.m_pRead = slice_read_func;
    zip.m_pIO_opaque = &slice;

    if (!mz_zip_reader_init(&zip, footer->payload_size, 0)) {
        fwprintf(stderr, L"[ERROR] Embedded runtime archive is corrupted (init err=%d).\n",
                 (int)mz_zip_get_last_error(&zip));
        return FALSE;
    }

    mz_uint total = mz_zip_reader_get_num_files(&zip);
    wprintf(L"[RealSense Collector] Menyiapkan runtime aplikasi (%u file, hanya saat pertama kali dijalankan)...\n",
            (unsigned)total);
    fflush(stdout);

    BOOL ok = TRUE;
    for (mz_uint i = 0; i < total; i++) {
        mz_zip_archive_file_stat st;
        if (!mz_zip_reader_file_stat(&zip, i, &st)) {
            ok = FALSE;
            break;
        }

        wchar_t rel_w[2048];
        if (MultiByteToWideChar(CP_UTF8, 0, st.m_filename, -1, rel_w, 2048) <= 0) {
            ok = FALSE;
            break;
        }
        if (contains_unsafe_relpath(rel_w)) {
            continue;
        }
        for (wchar_t *c = rel_w; *c; c++) {
            if (*c == L'/') *c = L'\\';
        }

        wchar_t full_w[4096];
        _snwprintf(full_w, 4095, L"%ls\\%ls", target_dir, rel_w);
        full_w[4095] = L'\0';

        if (mz_zip_reader_is_file_a_directory(&zip, i)) {
            if (!ensure_dir_tree_w(full_w)) {
                ok = FALSE;
                break;
            }
            continue;
        }

        if (!ensure_parent_dir_w(full_w)) {
            ok = FALSE;
            break;
        }

        HANDLE hOut = CreateFileW(full_w, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                                  FILE_ATTRIBUTE_NORMAL, NULL);
        if (hOut == INVALID_HANDLE_VALUE) {
            fwprintf(stderr, L"[ERROR] Failed writing file: %ls (err=%lu)\n", full_w, GetLastError());
            ok = FALSE;
            break;
        }

        BOOL extracted = mz_zip_reader_extract_to_callback(&zip, i, file_write_cb, (void *)hOut, 0);
        CloseHandle(hOut);
        if (!extracted) {
            fwprintf(stderr, L"[ERROR] Failed decompressing entry: %ls\n", rel_w);
            ok = FALSE;
            break;
        }

        if (total >= 20 && ((i + 1) % (total / 5 + 1) == 0 || i + 1 == total)) {
            unsigned pct = (unsigned)(((uint64_t)(i + 1) * 100ULL) / (uint64_t)total);
            wprintf(L"  -> Ekstraksi %u%% (%u/%u)\n", pct, (unsigned)(i + 1), (unsigned)total);
            fflush(stdout);
        }
    }

    mz_zip_reader_end(&zip);
    return ok;
}

static void append_quoted_arg(wchar_t *cmd, size_t cap, const wchar_t *arg) {
    size_t cur = wcslen(cmd);
    if (cur > 0 && cur + 1 < cap) {
        cmd[cur++] = L' ';
        cmd[cur] = L'\0';
    }

    BOOL need_quote = (arg[0] == L'\0');
    for (const wchar_t *p = arg; *p; p++) {
        if (*p == L' ' || *p == L'\t' || *p == L'"') {
            need_quote = TRUE;
            break;
        }
    }

    if (!need_quote) {
        wcsncat(cmd, arg, cap - wcslen(cmd) - 1);
        return;
    }

    if (wcslen(cmd) + 1 < cap) wcscat(cmd, L"\"");
    size_t backslashes = 0;
    for (const wchar_t *p = arg; *p; p++) {
        if (*p == L'\\') {
            backslashes++;
        } else if (*p == L'"') {
            for (size_t b = 0; b < backslashes * 2 + 1; b++) {
                if (wcslen(cmd) + 1 < cap) wcscat(cmd, L"\\");
            }
            if (wcslen(cmd) + 1 < cap) wcscat(cmd, L"\"");
            backslashes = 0;
        } else {
            for (size_t b = 0; b < backslashes; b++) {
                if (wcslen(cmd) + 1 < cap) wcscat(cmd, L"\\");
            }
            backslashes = 0;
            size_t l = wcslen(cmd);
            if (l + 1 < cap) {
                cmd[l] = *p;
                cmd[l + 1] = L'\0';
            }
        }
    }
    for (size_t b = 0; b < backslashes * 2; b++) {
        if (wcslen(cmd) + 1 < cap) wcscat(cmd, L"\\");
    }
    if (wcslen(cmd) + 1 < cap) wcscat(cmd, L"\"");
}

static BOOL WINAPI ignore_ctrl_c_in_parent(DWORD ctrl_type) {
    /* Let the child Python process sharing this console handle Ctrl+C / Break cleanly. */
    if (ctrl_type == CTRL_C_EVENT || ctrl_type == CTRL_BREAK_EVENT) {
        return TRUE;
    }
    return FALSE;
}

int wmain(int argc, wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);

    /* Helper mode invoked by backend directory_service.py for native Windows folder dialog */
    if (argc >= 2 && wcscmp(argv[1], L"--pick-directory") == 0) {
        const wchar_t *start_dir = (argc >= 3) ? argv[2] : L"";
        return run_native_folder_picker(start_dir);
    }

    wchar_t exe_path[4096];
    DWORD nlen = GetModuleFileNameW(NULL, exe_path, 4095);
    if (nlen == 0 || nlen >= 4095) {
        fwprintf(stderr, L"[ERROR] Could not determine executable path.\n");
        return 1;
    }
    exe_path[nlen] = L'\0';

    wchar_t exe_dir[4096];
    wcscpy(exe_dir, exe_path);
    wchar_t *last_sep = wcsrchr(exe_dir, L'\\');
    if (last_sep) *last_sep = L'\0';

    HANDLE hExe = CreateFileW(exe_path, GENERIC_READ,
                              FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                              NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (hExe == INVALID_HANDLE_VALUE) {
        fwprintf(stderr, L"[ERROR] Cannot open executable for reading (err=%lu).\n", GetLastError());
        return 1;
    }

    LARGE_INTEGER file_size;
    if (!GetFileSizeEx(hExe, &file_size) || file_size.QuadPart < (LONGLONG)sizeof(RscFooter)) {
        fwprintf(stderr, L"[ERROR] Invalid executable size.\n");
        CloseHandle(hExe);
        return 1;
    }

    LARGE_INTEGER footer_pos;
    footer_pos.QuadPart = file_size.QuadPart - (LONGLONG)sizeof(RscFooter);
    RscFooter footer;
    DWORD got = 0;
    if (!SetFilePointerEx(hExe, footer_pos, NULL, FILE_BEGIN) ||
        !ReadFile(hExe, &footer, sizeof(footer), &got, NULL) ||
        got != sizeof(footer) ||
        memcmp(footer.magic, RSC_MAGIC, 8) != 0) {
        fwprintf(stderr, L"[ERROR] Missing embedded runtime payload footer (magic mismatch).\n");
        CloseHandle(hExe);
        return 1;
    }

    wchar_t base_appdata[4096];
    DWORD env_len = GetEnvironmentVariableW(L"LOCALAPPDATA", base_appdata, 4095);
    if (env_len == 0 || env_len >= 4095) {
        GetTempPathW(4095, base_appdata);
    }

    wchar_t app_root[4096];
    _snwprintf(app_root, 4095, L"%ls\\RealSenseCollector", base_appdata);
    app_root[4095] = L'\0';

    wchar_t runtime_folder[128];
    _snwprintf(runtime_folder, 127, L"runtime-%016llx", (unsigned long long)footer.build_hash);
    runtime_folder[127] = L'\0';

    wchar_t runtime_dir[4096];
    _snwprintf(runtime_dir, 4095, L"%ls\\%ls", app_root, runtime_folder);
    runtime_dir[4095] = L'\0';

    wchar_t ready_marker[4096];
    _snwprintf(ready_marker, 4095, L"%ls\\.ready", runtime_dir);
    ready_marker[4095] = L'\0';

    wchar_t mutex_name[160];
    _snwprintf(mutex_name, 159, L"Local\\RealSenseCollectorExtract_%016llx",
               (unsigned long long)footer.build_hash);
    mutex_name[159] = L'\0';

    HANDLE hMutex = CreateMutexW(NULL, FALSE, mutex_name);
    if (hMutex) WaitForSingleObject(hMutex, INFINITE);

    if (GetFileAttributesW(ready_marker) == INVALID_FILE_ATTRIBUTES) {
        delete_tree_w(runtime_dir);
        if (!extract_payload(hExe, &footer, runtime_dir)) {
            if (hMutex) {
                ReleaseMutex(hMutex);
                CloseHandle(hMutex);
            }
            CloseHandle(hExe);
            return 1;
        }
        HANDLE hReady = CreateFileW(ready_marker, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                                    FILE_ATTRIBUTE_NORMAL, NULL);
        if (hReady != INVALID_HANDLE_VALUE) {
            const char *ok_msg = "ok\n";
            DWORD w = 0;
            WriteFile(hReady, ok_msg, 3, &w, NULL);
            CloseHandle(hReady);
        }
        cleanup_old_runtimes(app_root, runtime_folder);
    }

    if (hMutex) {
        ReleaseMutex(hMutex);
        CloseHandle(hMutex);
    }
    CloseHandle(hExe);

    /* Configure child process environment */
    wchar_t frontend_dist[4096];
    _snwprintf(frontend_dist, 4095, L"%ls\\app\\frontend_dist", runtime_dir);
    frontend_dist[4095] = L'\0';

    SetEnvironmentVariableW(L"RS_COLLECTOR_EXE_DIR", exe_dir);
    SetEnvironmentVariableW(L"RS_PICKER_EXE", exe_path);
    SetEnvironmentVariableW(L"FRONTEND_DIST_DIR", frontend_dist);
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");

    wchar_t *old_path = (wchar_t *)calloc(PATH_CAP, sizeof(wchar_t));
    wchar_t *new_path = (wchar_t *)calloc(PATH_CAP + 8192, sizeof(wchar_t));
    if (old_path && new_path) {
        GetEnvironmentVariableW(L"PATH", old_path, PATH_CAP - 1);
        _snwprintf(
            new_path, PATH_CAP + 8191,
            L"%ls\\python;%ls\\python\\Scripts;%ls\\python\\Lib\\site-packages\\pyrealsense2;"
            L"%ls\\python\\Lib\\site-packages\\cv2;%ls\\python\\Lib\\site-packages\\numpy.libs;%ls",
            runtime_dir, runtime_dir, runtime_dir, runtime_dir, runtime_dir, old_path);
        SetEnvironmentVariableW(L"PATH", new_path);
    }
    free(old_path);
    free(new_path);

    wchar_t python_exe[4096];
    _snwprintf(python_exe, 4095, L"%ls\\python\\python.exe", runtime_dir);
    python_exe[4095] = L'\0';

    wchar_t entry_py[4096];
    _snwprintf(entry_py, 4095, L"%ls\\app\\backend\\desktop_main.py", runtime_dir);
    entry_py[4095] = L'\0';

    wchar_t *cmd_line = (wchar_t *)calloc(PATH_CAP, sizeof(wchar_t));
    if (!cmd_line) return 1;

    append_quoted_arg(cmd_line, PATH_CAP, python_exe);
    append_quoted_arg(cmd_line, PATH_CAP, L"-s");
    append_quoted_arg(cmd_line, PATH_CAP, L"-E");
    append_quoted_arg(cmd_line, PATH_CAP, entry_py);
    for (int i = 1; i < argc; i++) {
        append_quoted_arg(cmd_line, PATH_CAP, argv[i]);
    }

    HANDLE hJob = CreateJobObjectW(NULL, NULL);
    if (hJob) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION jeli;
        memset(&jeli, 0, sizeof(jeli));
        jeli.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(hJob, JobObjectExtendedLimitInformation, &jeli, sizeof(jeli));
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    memset(&pi, 0, sizeof(pi));
    si.cb = sizeof(si);

    SetConsoleCtrlHandler(ignore_ctrl_c_in_parent, TRUE);

    BOOL launched = CreateProcessW(
        python_exe,
        cmd_line,
        NULL,
        NULL,
        TRUE,
        0,
        NULL,
        exe_dir,
        &si,
        &pi);
    free(cmd_line);

    if (!launched) {
        fwprintf(stderr, L"[ERROR] Failed launching embedded Python runtime (err=%lu).\n", GetLastError());
        if (hJob) CloseHandle(hJob);
        return 1;
    }

    if (hJob) {
        AssignProcessToJobObject(hJob, pi.hProcess);
    }

    WaitForSingleObject(pi.hProcess, INFINITE);

    DWORD child_exit = 0;
    GetExitCodeProcess(pi.hProcess, &child_exit);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    if (hJob) CloseHandle(hJob);

    return (int)child_exit;
}
