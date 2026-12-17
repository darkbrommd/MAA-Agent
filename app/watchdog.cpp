// Portable Windows x64 monitor. No Python, Qt, graphics or persistent registration.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <winhttp.h>
#include <cstdint>
#include <string>
#include <cstdlib>

struct Channel {
    volatile DWORD stop, pulse, timeout, seq, length;
    char data[32768 - 20];
};
static_assert(sizeof(Channel) == 32768);

struct Http {
    HINTERNET h;
    ~Http() { if (h) WinHttpCloseHandle(h); }
};
struct Message { std::wstring url; std::string body; };

static bool post(const Message& msg) {
    URL_COMPONENTS url{};
    url.dwStructSize = sizeof(url);
    url.dwHostNameLength = url.dwUrlPathLength = url.dwUserNameLength = url.dwPasswordLength = DWORD(-1);
    if (!WinHttpCrackUrl(msg.url.c_str(), 0, 0, &url) || url.dwUserNameLength || url.dwPasswordLength)
        return false;
    const std::wstring host(url.lpszHostName, url.dwHostNameLength);
    const std::wstring path(url.lpszUrlPath, url.dwUrlPathLength);
    const DWORD access = host == L"127.0.0.1" || host == L"localhost"
        ? WINHTTP_ACCESS_TYPE_NO_PROXY : WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY;
    Http session{WinHttpOpen(L"MAA-Agent", access,
                             WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0)};
    if (!session.h) return false;
    WinHttpSetTimeouts(session.h, 3000, 3000, 3000, 4000);
    Http server{WinHttpConnect(session.h, host.c_str(), url.nPort, 0)};
    if (!server.h) return false;
    Http request{WinHttpOpenRequest(server.h, L"POST", path.c_str(), nullptr, nullptr, nullptr,
                                    url.nScheme == INTERNET_SCHEME_HTTPS ? WINHTTP_FLAG_SECURE : 0)};
    DWORD policy = WINHTTP_OPTION_REDIRECT_POLICY_NEVER;
    if (!request.h || !WinHttpSetOption(request.h, WINHTTP_OPTION_REDIRECT_POLICY, &policy, sizeof(policy)))
        return false;
    const DWORD size = static_cast<DWORD>(msg.body.size());
    if (!WinHttpSendRequest(request.h, L"Content-Type: application/json; charset=utf-8\r\n", DWORD(-1),
                            const_cast<char*>(msg.body.data()), size, size, 0) ||
        !WinHttpReceiveResponse(request.h, nullptr)) return false;
    DWORD code = 0, n = sizeof(code);
    return WinHttpQueryHeaders(request.h, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                               nullptr, &code, &n, nullptr) && code >= 200 && code < 300;
}

static DWORD WINAPI deliver(void* arg) {
    const auto& msg = *static_cast<Message*>(arg);
    if (post(msg)) return 0;
    Sleep(1500);
    return post(msg) ? 0 : 1;
}

static bool notify(Channel* ch, int index) {
    if (ch->stop) return true;
    const DWORD seq = ch->seq, size = ch->length;
    if (!size) return true;
    if ((seq & 1) || size > sizeof ch->data) return false;
    std::string data(ch->data, size);
    if (seq != ch->seq) return false;
    auto end = data.find('\0');
    if (end == std::string::npos) return false;
    Message msg;
    msg.url.resize(end);
    int len = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, data.data(), int(end),
                                  msg.url.data(), int(end));
    if (!len) return false;
    msg.url.resize(len);
    for (int i = 0; i <= index; ++i) {
        if (end == std::string::npos) return false;
        auto start = end + 1;
        end = data.find('\0', start);
        msg.body = data.substr(start, end - start);
    }
    // Bound even a stuck resolver/proxy. The living Agent can replace a failed helper.
    HANDLE worker = CreateThread(nullptr, 0, deliver, &msg, 0, nullptr);
    if (!worker) return false;
    if (WaitForSingleObject(worker, 25000) != WAIT_OBJECT_0) ExitProcess(4);
    DWORD result = 1;
    GetExitCodeThread(worker, &result);
    CloseHandle(worker);
    return result == 0;
}

struct Manager {
    HANDLE section = nullptr, process = nullptr;
    volatile DWORD* pid = nullptr;
    DWORD attached = 0;

    void clear() {
        if (process) CloseHandle(process);
        if (pid) UnmapViewOfFile(const_cast<DWORD*>(pid));
        if (section) CloseHandle(section);
        process = section = nullptr;
        pid = nullptr;
    }

    bool crashed(const std::wstring& name) {
        if (process) {
            if (*pid != attached) { clear(); return false; }
            if (WaitForSingleObject(process, 0) == WAIT_TIMEOUT) return false;
            bool unexpected = *pid == attached;
            clear();
            return unexpected;
        }
        section = OpenFileMappingW(FILE_MAP_READ, FALSE, name.c_str());
        if (!section) return false;
        pid = static_cast<volatile DWORD*>(MapViewOfFile(section, FILE_MAP_READ, 0, 0, 4));
        if (pid && (attached = *pid) != 0) process = OpenProcess(SYNCHRONIZE, FALSE, attached);
        if (!process) clear();
        return false;
    }
};

int wmain(int argc, wchar_t** argv) {
    if (argc != 5) return 2;
    const std::wstring name = std::wstring(L"Local\\") + argv[1];
    HANDLE owner = reinterpret_cast<HANDLE>(_wcstoui64(argv[3], nullptr, 10));
    HANDLE section = reinterpret_cast<HANDLE>(_wcstoui64(argv[2], nullptr, 10));
    auto ch = static_cast<Channel*>(MapViewOfFile(section, FILE_MAP_READ, 0, 0, sizeof(Channel)));
    if (!ch || !GetProcessId(owner)) return 2;
    const bool gui = wcscmp(argv[4], L"manager") == 0;
    HANDLE mutex = CreateMutexW(nullptr, FALSE, name.c_str());
    if (!mutex) return 2;
    DWORD lock = WaitForSingleObject(mutex, 30000);
    if (lock != WAIT_OBJECT_0 && lock != WAIT_ABANDONED) return 2;
    HANDLE ready = CreateEventW(nullptr, TRUE, TRUE, (name + L"_ready").c_str());
    if (!ready) return 2;
    HANDLE pauseMap = OpenFileMappingW(FILE_MAP_READ, FALSE, (name + L"_pause").c_str());
    auto pause = pauseMap ? static_cast<volatile BYTE*>(MapViewOfFile(pauseMap, FILE_MAP_READ, 0, 0, 1)) : nullptr;
    Manager manager;
    DWORD last = 0;
    ULONGLONG changed = 0;
    bool warned = false;
    for (;;) {
        if (ch->stop) return 0;
        if (pause && *pause == 2) return 6;
        DWORD state = WaitForSingleObject(owner, 0);
        if (state == WAIT_OBJECT_0) {
            CloseHandle(ready);
            return notify(ch, gui ? 3 : 0) ? 0 : 3;
        }
        if (state != WAIT_TIMEOUT) return 2;
        if (gui) {
            HANDLE agent = OpenEventW(SYNCHRONIZE, FALSE, (name + L"_agent").c_str());
            if (agent) { CloseHandle(agent); return 5; }
        } else if (manager.crashed(name + L"_manager")) notify(ch, 2);
        ULONGLONG now = 0;
        QueryUnbiasedInterruptTime(&now); // excludes sleep and hibernation
        if (ch->pulse != last) {
            last = ch->pulse;
            changed = now;
            warned = false;
        } else if (!warned && now - changed >= ch->timeout * 10000000ULL) {
            warned = true;
            notify(ch, 1);
        }
        WaitForSingleObject(owner, 2000);
    }
}
