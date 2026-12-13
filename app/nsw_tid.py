"""
nsw_tid.py – Title-ID aus Switch-Spieldateien lesen (NSP, NSZ, XCI, XCZ), ohne Dateinamen.

Reihenfolge:
  1. Title-ID im Dateinamen
  2. Ticket-Namen (<RightsID>.tik) bzw. .cnmt.xml im NSP
  3. NCA-Header entschlüsseln (braucht header_key aus prod.keys) -> Program-ID

Spielnamen kommen aus titledb (einmaliger Download, nur ID+Name werden gespeichert).
"""

import json
import re
import struct
import urllib.request
from collections import Counter
from pathlib import Path

TID_RE = re.compile(r"(01[0-9A-Fa-f]{14})")
EXTS = (".nsp", ".nsz", ".xci", ".xcz")
KEY_PATHS = [Path("/userdata/bios/switch/prod.keys"), Path("/userdata/bios/switch/keys/prod.keys"),
             Path("/userdata/bios/switch/keys.txt"), Path.home() / ".switch/prod.keys"]
TITLEDB_URL = "https://raw.githubusercontent.com/blawar/titledb/master/US.en.json"


def base_tid(tid):
    """Update (…800) und DLC (…1xxx) auf die Basis-Title-ID zurückführen."""
    return f"{int(tid, 16) & ~0x1FFF:016X}"


# =========================================================================== Schlüssel
def load_keys():
    """Alle Schlüssel aus prod.keys als {name: bytes}."""
    for p in KEY_PATHS:
        try:
            keys = {}
            for line in p.read_text(errors="ignore").splitlines():
                k, _, v = line.partition("=")
                try:
                    keys[k.strip().lower()] = bytes.fromhex(v.strip())
                except ValueError:
                    pass
            if keys:
                return keys
        except OSError:
            continue
    return {}


def load_header_key():
    k = load_keys().get("header_key")
    return k if k and len(k) == 32 else None


# =========================================================================== AES (rein Python)
_SBOX = [0] * 256
_INV = [0] * 256


def _init_sbox():
    p = q = 1
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ (((q << 1) | (q >> 7)) & 0xFF) ^ (((q << 2) | (q >> 6)) & 0xFF) \
            ^ (((q << 3) | (q >> 5)) & 0xFF) ^ (((q << 4) | (q >> 4)) & 0xFF) ^ 0x63
        _SBOX[p] = x
        _INV[x] = p
        if p == 1:
            break
    _SBOX[0] = 0x63
    _INV[0x63] = 0


_init_sbox()


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


def _expand(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rc = 1
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= rc
            rc = _xt(rc)
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    return [sum(w[r * 4:r * 4 + 4], []) for r in range(11)]


def _add(s, k):
    return [a ^ b for a, b in zip(s, k)]


def _enc(rk, b):
    s = _add(list(b), rk[0])
    for r in range(1, 11):
        s = [_SBOX[x] for x in s]
        s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]
        if r != 10:
            n = []
            for c in range(4):
                a = s[c * 4:c * 4 + 4]
                n += [_mul(a[0], 2) ^ _mul(a[1], 3) ^ a[2] ^ a[3],
                      a[0] ^ _mul(a[1], 2) ^ _mul(a[2], 3) ^ a[3],
                      a[0] ^ a[1] ^ _mul(a[2], 2) ^ _mul(a[3], 3),
                      _mul(a[0], 3) ^ a[1] ^ a[2] ^ _mul(a[3], 2)]
            s = n
        s = _add(s, rk[r])
    return bytes(s)


def _dec(rk, b):
    s = _add(list(b), rk[10])
    for r in range(9, -1, -1):
        s = [s[(i - 4 * (i % 4)) % 16] for i in range(16)]
        s = [_INV[x] for x in s]
        s = _add(s, rk[r])
        if r:
            n = []
            for c in range(4):
                a = s[c * 4:c * 4 + 4]
                n += [_mul(a[0], 14) ^ _mul(a[1], 11) ^ _mul(a[2], 13) ^ _mul(a[3], 9),
                      _mul(a[0], 9) ^ _mul(a[1], 14) ^ _mul(a[2], 11) ^ _mul(a[3], 13),
                      _mul(a[0], 13) ^ _mul(a[1], 9) ^ _mul(a[2], 14) ^ _mul(a[3], 11),
                      _mul(a[0], 11) ^ _mul(a[1], 13) ^ _mul(a[2], 9) ^ _mul(a[3], 14)]
            s = n
    return bytes(s)


def _py_xts(key, sector, data):
    k1, k2 = _expand(key[:16]), _expand(key[16:])
    t = int.from_bytes(_enc(k2, sector.to_bytes(16, "big")), "little")
    out = bytearray()
    for i in range(0, len(data), 16):
        tb = t.to_bytes(16, "little")
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], tb))
        out += bytes(a ^ b for a, b in zip(_dec(k1, blk), tb))
        t <<= 1
        if t >> 128:
            t = (t & ((1 << 128) - 1)) ^ 0x87
    return bytes(out)


def _py_ecb(key, data):
    rk = _expand(key)
    return b"".join(_dec(rk, data[i:i + 16]) for i in range(0, len(data), 16))


def _py_ctr(key, ctr, data):
    rk = _expand(key)
    c = int.from_bytes(ctr, "big")
    out = bytearray()
    for i in range(0, len(data), 16):
        ks = _enc(rk, (c & ((1 << 128) - 1)).to_bytes(16, "big"))
        out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
        c += 1
    return bytes(out)


try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    def xts_decrypt(key, sector, data):
        d = Cipher(algorithms.AES(key), modes.XTS(sector.to_bytes(16, "big"))).decryptor()
        return d.update(data) + d.finalize()

    def ecb_decrypt(key, data):
        d = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
        return d.update(data) + d.finalize()

    def ctr_decrypt(key, ctr, data):
        d = Cipher(algorithms.AES(key), modes.CTR(ctr)).decryptor()
        return d.update(data) + d.finalize()
except Exception:  # noqa: BLE001
    xts_decrypt, ecb_decrypt, ctr_decrypt = _py_xts, _py_ecb, _py_ctr


# =========================================================================== Container
def _read_fs(f, base, magic, entry_size):
    """PFS0/HFS0 lesen -> [(name, abs_offset, size)]"""
    f.seek(base)
    hdr = f.read(16)
    if hdr[:4] != magic:
        return []
    n, strsize = struct.unpack_from("<II", hdr, 4)
    if n > 10000:
        return []
    entries = f.read(n * entry_size)
    strs = f.read(strsize)
    data_start = base + 16 + n * entry_size + strsize
    out = []
    for i in range(n):
        off, size, soff = struct.unpack_from("<QQI", entries, i * entry_size)
        name = strs[soff:strs.find(b"\0", soff)].decode("utf-8", "replace")
        out.append((name, data_start + off, size))
    return out


def _nca_tid(f, offset, key):
    f.seek(offset + 0x200)
    enc = f.read(0x200)
    if len(enc) < 0x200:
        return None
    dec = xts_decrypt(key, 1, enc)
    if dec[:3] != b"NCA":
        return None
    return f"{struct.unpack_from('<Q', dec, 0x10)[0]:016X}"


def tid_from_file(path, key=None):
    m = TID_RE.search(Path(path).name)
    if m:
        return base_tid(m.group(1))
    ids = []
    with open(path, "rb") as f:
        head = f.read(0x200)
        if head[:4] == b"PFS0":                                   # NSP / NSZ
            files = _read_fs(f, 0, b"PFS0", 0x18)
            for name, off, size in files:
                low = name.lower()
                if low.endswith(".tik"):
                    m = TID_RE.match(name)
                    if m:
                        return base_tid(m.group(1))
                if low.endswith(".cnmt.xml") and size < 1 << 20:
                    f.seek(off)
                    m = re.search(rb"<Id>0x(01[0-9a-fA-F]{14})</Id>", f.read(size))
                    if m:
                        return base_tid(m.group(1).decode())
            ncas = [(o, s) for n, o, s in files if n.lower().endswith((".nca", ".ncz"))]
        else:                                                     # XCI / XCZ
            ncas = []
            for start in (0, 0x1000):                              # mit/ohne Key-Area
                f.seek(start + 0x100)
                h = f.read(0x40)
                if h[:4] == b"HEAD":
                    root_off = start + struct.unpack_from("<Q", h, 0x30)[0]
                    for name, off, size in _read_fs(f, root_off, b"HFS0", 0x40):
                        if name == "secure":
                            ncas = [(o, s) for n, o, s in _read_fs(f, off, b"HFS0", 0x40)
                                    if n.lower().endswith((".nca", ".ncz"))]
                    break
        if key:
            for off, size in ncas[:20]:
                t = _nca_tid(f, off, key)
                if t:
                    ids.append(base_tid(t))
    return Counter(ids).most_common(1)[0][0] if ids else None


# =========================================================================== Scan + Cache
def scan(rom_dir, cache_file, progress=None):
    """Gibt {tid: dateiname_stem} zurück. Cache nach Pfad/Größe/mtime."""
    rom_dir = Path(rom_dir)
    try:
        cache = json.loads(Path(cache_file).read_text())
    except (OSError, ValueError):
        cache = {}
    key = None
    files = [p for p in rom_dir.rglob("*") if p.suffix.lower() in EXTS] if rom_dir.exists() else []
    result, new_cache, unknown = {}, {}, []
    for i, p in enumerate(sorted(files)):
        if progress:
            progress(i, len(files))
        st = p.stat()
        sig = [st.st_size, int(st.st_mtime)]
        c = cache.get(str(p))
        if c and c[:2] == sig:
            tid = c[2]
        else:
            if key is None:
                key = load_header_key() or b""
            try:
                tid = tid_from_file(p, key or None)
            except Exception as e:  # noqa: BLE001
                print(f"Scan-Fehler {p.name}: {e}")
                tid = None
        new_cache[str(p)] = sig + [tid]
        if tid:
            result.setdefault(tid, p.stem)
        else:
            unknown.append(p.name)
    try:
        Path(cache_file).write_text(json.dumps(new_cache))
    except OSError:
        pass
    if unknown:
        print(f"Keine Title-ID für {len(unknown)} Datei(en):", ", ".join(unknown[:20]))
    if key == b"":
        print("Hinweis: header_key nicht gefunden (prod.keys) – nur Dateiname/Ticket ausgewertet.")
    return result


# =========================================================================== titledb
def load_names(names_file):
    try:
        return json.loads(Path(names_file).read_text())
    except (OSError, ValueError):
        return {}


def update_names(names_file, progress=None):
    """titledb streamen, nur Basis-ID -> Name (names.json) und Icon-URL (icons.json) behalten."""
    req = urllib.request.Request(TITLEDB_URL, headers={"User-Agent": "sx-mod-manager/1.0 (+Batocera)"})
    names, icons, done = {}, {}, 0
    cur = {}
    with urllib.request.urlopen(req, timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        for raw in r:
            done += len(raw)
            if progress and done % (1 << 20) < len(raw):
                progress(done, total)
            if not raw.startswith(b'        "'):                # nur Felder auf Objektebene
                if raw.startswith(b"    }"):
                    _store(cur, names, icons)
                    cur = {}
                continue
            line = raw.decode("utf-8", "replace").strip().rstrip(",")
            for key in ("id", "name", "iconUrl"):
                pre = f'"{key}": '
                if line.startswith(pre) and line[len(pre):] != "null":
                    try:
                        cur[key] = json.loads(line[len(pre):])
                    except ValueError:
                        pass
    Path(names_file).write_text(json.dumps(names, ensure_ascii=False))
    Path(names_file).with_name("icons.json").write_text(json.dumps(icons))
    return len(names)


def _store(cur, names, icons):
    tid = str(cur.get("id") or "").upper()
    if TID_RE.fullmatch(tid) and int(tid, 16) & 0x1FFF == 0:
        if cur.get("name"):
            names.setdefault(tid, cur["name"])
        if cur.get("iconUrl"):
            icons.setdefault(tid, cur["iconUrl"])


# =========================================================================== Spielversion
# Die angezeigte Version (z. B. "1.6.0") steht in control.nacp (RomFS der Control-NCA).
NCA_CONTROL = 2


def _nca_header(f, off, keys):
    f.seek(off)
    enc = f.read(0xC00)
    if len(enc) < 0xC00 or not keys.get("header_key"):
        return None
    hdr = b"".join(xts_decrypt(keys["header_key"], i, enc[i * 0x200:(i + 1) * 0x200])
                   for i in range(6))
    return hdr if hdr[0x200:0x203] == b"NCA" else None


def _section_reader(f, off, hdr, idx, keys, tickets):
    """Liefert read(rel_off, n) für entschlüsselte Daten einer NCA-Sektion."""
    start = struct.unpack_from("<I", hdr, 0x240 + idx * 0x10)[0] * 0x200
    fsh = hdr[0x400 + idx * 0x200:0x600 + idx * 0x200]
    crypt = fsh[4]
    kg = max(hdr[0x206], hdr[0x220])
    kidx = kg - 1 if kg else 0
    rights = hdr[0x230:0x240]
    if crypt == 1:                                       # unverschlüsselt
        key = None
    elif any(rights):
        tk = tickets.get(rights.hex().upper())
        kek = keys.get(f"titlekek_{kidx:02x}")
        if not tk or not kek:
            raise KeyError("Titlekey/Ticket fehlt")
        key = ecb_decrypt(kek, tk)
    else:
        kak = keys.get(f"key_area_key_application_{kidx:02x}")
        if not kak:
            raise KeyError(f"key_area_key_application_{kidx:02x} fehlt")
        key = ecb_decrypt(kak, hdr[0x320:0x330])         # Eintrag 2 = AES-CTR-Schlüssel
    nonce = bytes(reversed(fsh[0x140:0x148]))

    def read(rel, n):
        a = start + rel
        a0 = a & ~0xF
        f.seek(off + a0)
        data = f.read(n + (a - a0) + 15 & ~0xF)
        if key:
            ctr = nonce + (a0 >> 4).to_bytes(8, "big")
            data = ctr_decrypt(key, ctr, data)
        return data[a - a0:a - a0 + n]
    return read, fsh


def _nacp_version(f, off, hdr, keys, tickets):
    read, fsh = _section_reader(f, off, hdr, 0, keys, tickets)
    if fsh[2] != 0 or fsh[0x8:0xC] != b"IVFC":           # Sektion 0 muss RomFS sein
        return None
    lvl = struct.unpack_from("<Q", fsh, 0x90)[0]         # IVFC-Level 6 = RomFS-Daten
    rh = struct.unpack("<10Q", read(lvl, 0x50))
    fmeta_off, fmeta_size, data_off = rh[7], rh[8], rh[9]
    meta = read(lvl + fmeta_off, min(fmeta_size, 0x10000))
    i = 0
    while i + 0x20 <= len(meta):
        _par, _sib, foff, fsize, _h, nlen = struct.unpack_from("<IIQQII", meta, i)
        name = meta[i + 0x20:i + 0x20 + nlen]
        if name == b"control.nacp":
            raw = read(lvl + data_off + foff + 0x3060, 0x10)
            v = raw.split(b"\0")[0].decode("ascii", "ignore").strip()
            return v or None
        i += 0x20 + ((nlen + 3) & ~3)
    return None


def _containers(path):
    """[(name, abs_offset, size)] aller Dateien in NSP/XCI."""
    with open(path, "rb") as f:
        head = f.read(4)
        if head == b"PFS0":
            return _read_fs(f, 0, b"PFS0", 0x18)
        for start in (0, 0x1000):
            f.seek(start + 0x100)
            h = f.read(0x40)
            if h[:4] == b"HEAD":
                root = start + struct.unpack_from("<Q", h, 0x30)[0]
                out = []
                for name, off, _size in _read_fs(f, root, b"HFS0", 0x40):
                    if name in ("secure", "update", "normal"):
                        out += _read_fs(f, off, b"HFS0", 0x40) if name == "secure" else []
                return out
    return []


def versions_from_file(path, keys):
    """[(program_id, version)] aller Control-NCAs der Datei (Basis + Update)."""
    files = _containers(path)
    out = []
    with open(path, "rb") as f:
        tickets = {}
        for name, off, size in files:
            if name.lower().endswith(".tik") and size >= 0x190:
                f.seek(off + 0x180)
                tickets[name[:32].upper()] = f.read(0x10)
        for name, off, size in files:
            if not name.lower().endswith(".nca"):            # NCZ ist komprimiert -> nicht lesbar
                continue
            hdr = _nca_header(f, off, keys)
            if not hdr or hdr[0x205] != NCA_CONTROL:
                continue
            pid = f"{struct.unpack_from('<Q', hdr, 0x210)[0]:016X}"
            try:
                v = _nacp_version(f, off, hdr, keys, tickets)
            except Exception as e:  # noqa: BLE001
                print(f"Version {Path(path).name}: {e}")
                v = None
            if v:
                out.append((pid, v))
    return out


def _vkey(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v))


def scan_versions(paths, cache_file, progress=None):
    """{basis_tid: (version, aus_update)} – höchste gefundene Version je Spiel."""
    try:
        cache = json.loads(Path(cache_file).read_text())
    except (OSError, ValueError):
        cache = {}
    keys = None
    best, new_cache = {}, {}
    paths = sorted({str(p) for p in paths})
    for i, p in enumerate(paths):
        if progress:
            progress(i, len(paths))
        try:
            st = Path(p).stat()
        except OSError:
            continue
        sig = [st.st_size, int(st.st_mtime)]
        c = cache.get(p)
        if c and c[:2] == sig:
            found = c[2]
        else:
            if keys is None:
                keys = load_keys()
            try:
                found = versions_from_file(p, keys) if keys.get("header_key") else []
            except Exception as e:  # noqa: BLE001
                print(f"Version {Path(p).name}: {e}")
                found = []
        new_cache[p] = sig + [found]
        for pid, v in found:
            b = base_tid(pid)
            upd = int(pid, 16) & 0xFFF == 0x800
            if b not in best or _vkey(v) > _vkey(best[b][0]):
                best[b] = (v, upd)
    try:
        Path(cache_file).write_text(json.dumps(new_cache))
    except OSError:
        pass
    return best
