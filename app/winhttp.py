"""Download over HTTPS with Windows' own networking, which checks certificates the way Windows does."""
import ctypes
import os
import ssl
import urllib.error
import urllib.request
from ctypes import byref, c_int, c_void_p
from ctypes.wintypes import DWORD, LPCWSTR
from urllib.parse import urlsplit

AUTOMATIC_PROXY, NAMED_PROXY_OR_NONE = 4, 0
SECURE = 0x00800000
STATUS_CODE_AS_NUMBER = 19 | 0x20000000
# Date, name, authority, revocation check, invalid, revoked, purpose, any of these, and no secure connection.
CERTIFICATE_ERRORS = {12037, 12038, 12045, 12057, 12169, 12170, 12179, 12175, 12157}


class NotTrusted(OSError):
    pass


def _library():
    lib = ctypes.WinDLL("winhttp", use_last_error=True)
    for name, result, arguments in (
            ("WinHttpOpen", c_void_p, (LPCWSTR, DWORD, LPCWSTR, LPCWSTR, DWORD)),
            ("WinHttpSetTimeouts", c_int, (c_void_p, c_int, c_int, c_int, c_int)),
            ("WinHttpConnect", c_void_p, (c_void_p, LPCWSTR, ctypes.c_ushort, DWORD)),
            ("WinHttpOpenRequest", c_void_p, (c_void_p, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, c_void_p, DWORD)),
            ("WinHttpSendRequest", c_int, (c_void_p, LPCWSTR, DWORD, c_void_p, DWORD, DWORD, ctypes.c_size_t)),
            ("WinHttpReceiveResponse", c_int, (c_void_p, c_void_p)),
            ("WinHttpQueryHeaders", c_int, (c_void_p, DWORD, LPCWSTR, c_void_p, c_void_p, c_void_p)),
            ("WinHttpReadData", c_int, (c_void_p, c_void_p, DWORD, c_void_p)),
            ("WinHttpCloseHandle", c_int, (c_void_p,))):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, arguments
    return lib


def _need(result):
    """The result, or the Windows error when there is none."""
    if result:
        return result
    code = ctypes.get_last_error()
    if code in CERTIFICATE_ERRORS:
        raise NotTrusted("Windows does not trust the website's certificate (%d)" % code)
    raise OSError("Windows network error %d" % code)


def fetch(url, headers, limit, seconds=60, told=lambda size: None):
    """The body of a web page, read by Python, or by Windows when Python can't confirm the certificate.

    told(bytes so far) is called as it arrives."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=seconds) as reply:
            body = bytearray()
            while len(body) < limit:
                block = reply.read(min(262144, limit - len(body)))
                if not block:
                    break
                body += block
                told(len(body))
            return bytes(body)
    except urllib.error.URLError as error:
        if not (isinstance(error.reason, ssl.SSLCertVerificationError) and os.name == "nt"):
            raise
    # Python only knows the certificates already on this computer. Windows also gets missing ones
    # from Microsoft, as it does for a browser, and still refuses a website it can't trust.
    return get(url, headers, limit, seconds, told)


def get(url, headers, limit, seconds=60, told=lambda size: None):
    """The body of a web page, at most limit bytes."""
    parts, lib, handles = urlsplit(url), _library(), []

    def keep(handle):
        handles.append(_need(handle))
        return handle

    try:
        agent = headers.get("User-Agent")
        # Windows 8 and older don't know the first kind of access.
        session = keep(lib.WinHttpOpen(agent, AUTOMATIC_PROXY, None, None, 0)
                       or lib.WinHttpOpen(agent, NAMED_PROXY_OR_NONE, None, None, 0))
        _need(lib.WinHttpSetTimeouts(session, *[seconds * 1000] * 4))
        server = keep(lib.WinHttpConnect(session, parts.hostname, parts.port or 443, 0))
        request = keep(lib.WinHttpOpenRequest(server, "GET", parts.path, None, None, None, SECURE))
        lines = "".join("%s: %s\r\n" % item for item in headers.items() if item[0] != "User-Agent")
        _need(lib.WinHttpSendRequest(request, lines or None, len(lines), None, 0, 0, 0))
        _need(lib.WinHttpReceiveResponse(request, None))
        status, size = DWORD(), DWORD(ctypes.sizeof(DWORD))
        _need(lib.WinHttpQueryHeaders(request, STATUS_CODE_AS_NUMBER, None, byref(status), byref(size), None))
        if status.value != 200:
            raise urllib.error.HTTPError(url, status.value, "", None, None)
        body, block, count = bytearray(), ctypes.create_string_buffer(65536), DWORD()
        while len(body) < limit:
            _need(lib.WinHttpReadData(request, block, len(block), byref(count)))
            if not count.value:
                break
            body += block.raw[:count.value]
            told(len(body))
        return bytes(body[:limit])
    finally:
        for handle in reversed(handles):
            lib.WinHttpCloseHandle(handle)
