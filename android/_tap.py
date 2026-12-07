import re, subprocess, sys, time, os
DEV = os.environ.get("QS_DEV", "C6L7ZTZPCISSKF6H")
ADB = r"C:/Users/FIREBAT/AppData/Local/Android/Sdk/platform-tools/adb.exe"

def sh(*a):
    return subprocess.run([ADB, "-s", DEV] + list(a), capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stdout

def dump():
    sh("shell", "uiautomator", "dump", "/sdcard/u.xml")
    return sh("shell", "cat", "/sdcard/u.xml")

def find(xml, text, contains=False):
    for m in re.finditer(r'<node[^>]*>', xml):
        tag = m.group(0)
        t = re.search(r'text="([^"]*)"', tag)
        b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
        if not t or not b:
            continue
        val = t.group(1)
        hit = (text in val) if contains else (val == text)
        if hit:
            x = (int(b.group(1)) + int(b.group(3))) // 2
            y = (int(b.group(2)) + int(b.group(4))) // 2
            return x, y
    return None

def tap_text(text, contains=False, wait=1.0):
    pos = find(dump(), text, contains)
    print(("找到 " if pos else "没找到 ") + text, pos)
    if pos:
        sh("shell", "input", "tap", str(pos[0]), str(pos[1]))
        time.sleep(wait)
    return pos

def log_text():
    xml = dump()
    out = []
    for m in re.finditer(r'text="([^"]+)"', xml):
        out.append(m.group(1))
    return out

if __name__ == "__main__":
    if sys.argv[1] == "tap":
        tap_text(sys.argv[2], contains=(len(sys.argv) > 3 and sys.argv[3] == "c"))
    elif sys.argv[1] == "texts":
        for t in log_text():
            print(t.replace("&#10;", "\n"))
