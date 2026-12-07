# -*- coding: utf-8 -*-
"""不依赖 Gradle 的 APK 构建：AAR → classes.jar/so，aapt2 → javac → d8 → 打包 → 对齐 → 签名

用法：py -3 android/build.py
产物：android/out/qishui-helper.apk
"""
import glob
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.environ.get("ANDROID_SDK", r"C:\Users\FIREBAT\AppData\Local\Android\Sdk")
BT = os.path.join(SDK, "build-tools", "36.0.0")
PLATFORM = os.path.join(SDK, "platforms", "android-36", "android.jar")
LIBS = os.path.join(HERE, "libs")
OUT = os.path.join(HERE, "out")
# aapt2 不认中文路径，整个构建丢到 ASCII 临时目录里做
WORK = os.path.join(os.environ.get("TEMP", r"C://Temp"), "qs_apk_build")
BUILD = os.path.join(WORK, "build")
KEYSTORE = os.path.join(HERE, "debug.keystore")
KS_PASS = "android"
KS_ALIAS = "androiddebugkey"
ABI = "arm64-v8a"          # 只打 64 位，体积优先

# onnxruntime 只有内置 OCR 才需要（当前还没实现），默认不打，包从 6.7MB 降到 200KB 级
AARS = ["shizuku-api", "shizuku-aidl", "shizuku-provider"]
if "--with-ocr" in sys.argv:
    AARS.insert(0, "onnxruntime-android")


def run(cmd, **kw):
    label = " ".join(str(c) for c in cmd[:5])
    print("»", label, "..." if len(cmd) > 5 else "")
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **kw)
    if r.returncode != 0:
        print((r.stdout or "")[-3000:])
        print((r.stderr or "")[-3000:])
        raise SystemExit(f"失败：{cmd[0]}")
    return r


def unpack_aars():
    """把 AAR 解开，收集 classes.jar 和本 ABI 的 .so"""
    jars, sos = [], []
    aar_root = os.path.join(BUILD, "aar")
    for name in AARS:
        aar = os.path.join(LIBS, name + ".aar")
        if not os.path.isfile(aar):
            raise SystemExit(f"缺少依赖 {aar}")
        dst = os.path.join(aar_root, name)
        os.makedirs(dst, exist_ok=True)
        with zipfile.ZipFile(aar) as z:
            z.extractall(dst)
        jar = os.path.join(dst, "classes.jar")
        if os.path.isfile(jar):
            jars.append(jar)
        jni = os.path.join(dst, "jni", ABI)
        if os.path.isdir(jni):
            for so in glob.glob(os.path.join(jni, "*.so")):
                sos.append(so)
    return jars, sos


def stage_sources():
    """把清单/源码/资源拷到 ASCII 目录，避开 aapt2 的中文路径问题"""
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    shutil.copy2(os.path.join(HERE, "AndroidManifest.xml"), os.path.join(WORK, "AndroidManifest.xml"))
    shutil.copytree(os.path.join(HERE, "src"), os.path.join(WORK, "src"))
    for extra in ("res", "assets"):
        d = os.path.join(HERE, extra)
        if os.path.isdir(d):
            shutil.copytree(d, os.path.join(WORK, extra))
    os.makedirs(BUILD, exist_ok=True)


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    stage_sources()

    base_apk = os.path.join(BUILD, "base.apk")
    classes = os.path.join(BUILD, "classes")
    dex = os.path.join(BUILD, "dex")
    os.makedirs(classes, exist_ok=True)
    os.makedirs(dex, exist_ok=True)

    jars, sos = unpack_aars()
    print(f"依赖 jar: {len(jars)} 个，原生库: {[os.path.basename(s) for s in sos]}")

    # 1. aapt2 链接（清单 + 资源）
    res_dir = os.path.join(WORK, "res")
    cmd = [os.path.join(BT, "aapt2.exe"), "link", "-o", base_apk,
           "-I", PLATFORM, "--manifest", os.path.join(WORK, "AndroidManifest.xml"),
           "--min-sdk-version", "26", "--target-sdk-version", "34"]
    if os.path.isdir(res_dir):
        flat = os.path.join(BUILD, "res.zip")
        run([os.path.join(BT, "aapt2.exe"), "compile", "--dir", res_dir, "-o", flat])
        cmd += ["-R", flat, "--auto-add-overlay"]
    run(cmd)

    # 2. javac（依赖 jar 都放进 classpath）
    sources = glob.glob(os.path.join(WORK, "src", "**", "*.java"), recursive=True)
    if not sources:
        raise SystemExit("没有 java 源码")
    cp = os.pathsep.join([PLATFORM] + jars)
    run(["javac", "-encoding", "UTF-8", "--release", "17", "-nowarn",
         "-classpath", cp, "-d", classes] + sources)

    # 3. d8：自己的 class + 依赖 jar 一起转 dex（JAVA_HOME 可能指向 JDK8，直接用当前 java）
    inputs = glob.glob(os.path.join(classes, "**", "*.class"), recursive=True) + jars
    run(["java", "-Xmx2g", "-cp", os.path.join(BT, "lib", "d8.jar"),
         "com.android.tools.r8.D8", "--lib", PLATFORM, "--min-api", "26",
         "--output", dex] + inputs)

    # 4. 往 apk 里塞 dex / so / assets
    with zipfile.ZipFile(base_apk, "a", zipfile.ZIP_DEFLATED) as z:
        for dexfile in glob.glob(os.path.join(dex, "*.dex")):
            z.write(dexfile, os.path.basename(dexfile))
        for so in sos:
            z.write(so, "lib/%s/%s" % (ABI, os.path.basename(so)))
        assets_dir = os.path.join(WORK, "assets")
        if os.path.isdir(assets_dir):
            for root, _, files in os.walk(assets_dir):
                for f in files:
                    full = os.path.join(root, f)
                    rel = os.path.relpath(full, assets_dir).replace("\\", "/")
                    z.write(full, "assets/" + rel)

    # 5. 对齐 + 签名
    aligned = os.path.join(BUILD, "aligned.apk")
    run([os.path.join(BT, "zipalign.exe"), "-f", "4", base_apk, aligned])
    if not os.path.isfile(KEYSTORE):
        run(["keytool", "-genkeypair", "-v", "-keystore", KEYSTORE,
             "-storepass", KS_PASS, "-keypass", KS_PASS, "-alias", KS_ALIAS,
             "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
             "-dname", "CN=Android Debug,O=Android,C=US"])
    final = os.path.join(OUT, "qishui-helper.apk")
    run(["java", "-jar", os.path.join(BT, "lib", "apksigner.jar"), "sign",
         "--ks", KEYSTORE, "--ks-pass", "pass:" + KS_PASS,
         "--key-pass", "pass:" + KS_PASS, "--ks-key-alias", KS_ALIAS,
         "--out", final, aligned])
    run(["java", "-jar", os.path.join(BT, "lib", "apksigner.jar"), "verify", final])

    size = os.path.getsize(final)
    with zipfile.ZipFile(final) as z:
        names = z.namelist()
    print("\nOK %s" % final)
    print("   体积 %.1f MB" % (size / 1024 / 1024))
    print("   dex: %s" % [n for n in names if n.endswith(".dex")])
    print("   so : %s" % [n for n in names if n.endswith(".so")])


if __name__ == "__main__":
    main()
