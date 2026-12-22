"""Local-only PostgreSQL and HTTPS development bootstrap for Windows."""

import argparse
import ipaddress
import os
import secrets
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local"
ENV = ROOT / ".env"
DATA = LOCAL / "postgres"
PG = Path("D:/Program Files/PostgreSQL/bin")
PORT = "54379"


def read_env():
    values = {}
    for line in ENV.read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def configure():
    LOCAL.mkdir(exist_ok=True)
    if not ENV.exists():
        password = secrets.token_hex(32)
        values = {
            "LEXGUARD_DATABASE_URL": f"postgresql://lexguard:{password}@127.0.0.1:{PORT}/lexguard",
            "POSTGRES_PASSWORD": password,
            "LEXGUARD_KEY": Fernet.generate_key().decode(),
            "LEXGUARD_TOKENS": "demo:" + secrets.token_hex(32),
            "LEXGUARD_MODEL": "",
            "LEXGUARD_BASE_URL": "",
            "LEXGUARD_API_KEY": "",
        }
        with ENV.open("x", encoding="utf-8") as handle:
            handle.write("".join(f"{key}={value}\n" for key, value in values.items()))
    values = read_env()
    password = values.get("POSTGRES_PASSWORD", "")
    expected = f"postgresql://lexguard:{password}@127.0.0.1:{PORT}/lexguard"
    if not password or values.get("LEXGUARD_DATABASE_URL") != expected:
        raise RuntimeError(".env 中本机数据库配置不一致，请检查配置。")
    cert_file, key_file = LOCAL / "cert.pem", LOCAL / "key.pem"
    if cert_file.exists() != key_file.exists():
        raise RuntimeError("本机证书文件不完整，请恢复匹配的证书和私钥。")
    if not cert_file.exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
        now = datetime.now(timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(
                x509.SubjectAlternativeName(
                    [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
                ),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )
        with key_file.open("xb") as handle:
            handle.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
        with cert_file.open("xb") as handle:
            handle.write(cert.public_bytes(serialization.Encoding.PEM))
    return values


def pg_command(name, *args, env=None, required=True):
    exe = PG / (name + ".exe")
    if not exe.is_file():
        raise RuntimeError("未找到 PostgreSQL 16 的 bin 目录。")
    # On Windows a started postgres can inherit the capture pipe and keep
    # communicate() waiting for EOF even after pg_ctl has exited.
    start = name == "pg_ctl" and args[-1] == "start"
    result = subprocess.run(
        [str(exe), *map(str, args)],
        stdout=subprocess.DEVNULL if start else subprocess.PIPE,
        stderr=subprocess.DEVNULL if start else subprocess.PIPE,
        text=True,
        errors="replace",
        env=env,
        timeout=120,
    )
    if required and result.returncode:
        # Command output can contain credentials. Never print it.
        raise RuntimeError(f"{name} 执行失败，退出码 {result.returncode}。")
    return result


def running():
    return DATA.exists() and pg_command("pg_ctl", "-D", DATA, "status", required=False).returncode == 0


def setup():
    values = configure()
    password = values["POSTGRES_PASSWORD"]
    if not (DATA / "PG_VERSION").exists():
        if DATA.exists() and any(DATA.iterdir()):
            raise RuntimeError("本地数据库目录非空且未初始化，请人工检查。")
        # initdb requires a password file. It is removed immediately afterwards.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=LOCAL, delete=False) as handle:
            handle.write(password + "\n")
            password_file = Path(handle.name)
        try:
            pg_command(
                "initdb",
                "-D",
                DATA,
                "-U",
                "lexguard",
                "--encoding=UTF8",
                "--auth-host=scram-sha-256",
                "--auth-local=scram-sha-256",
                "--pwfile",
                password_file,
            )
        finally:
            password_file.unlink(missing_ok=True)
    if not running():
        pg_command(
            "pg_ctl",
            "-D",
            DATA,
            "-l",
            LOCAL / "postgres.log",
            "-w",
            "-o",
            f"-h 127.0.0.1 -p {PORT} -c password_encryption=scram-sha-256",
            "start",
        )
    env = {**os.environ, "PGPASSWORD": password, "PGCONNECT_TIMEOUT": "5"}
    args = ("-h", "127.0.0.1", "-p", PORT, "-U", "lexguard")
    exists = pg_command(
        "psql",
        *args,
        "-d",
        "postgres",
        "-tA",
        "-c",
        "SELECT 1 FROM pg_database WHERE datname='lexguard'",
        env=env,
    )
    if exists.stdout.strip() != "1":
        pg_command("createdb", *args, "lexguard", env=env)
    check = pg_command("psql", *args, "-d", "lexguard", "-tA", "-c", "SELECT 1", env=env)
    if check.stdout.strip() != "1":
        raise RuntimeError("本地数据库连接验证失败。")
    print("LexGuard 独立 PostgreSQL 已启动，127.0.0.1:54379。")


def serve():
    values = read_env()
    env = {**os.environ, **values}
    # Only the loopback development server can issue simulated codes for .test addresses.
    if not env.get("LEXGUARD_SMTP_HOST"):
        env.setdefault("LEXGUARD_DEV_CODES", "1")
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "lexguard.api:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8443",
        "--ssl-certfile",
        str(LOCAL / "cert.pem"),
        "--ssl-keyfile",
        str(LOCAL / "key.pem"),
        "--no-access-log",
        "--no-proxy-headers",
    ]
    process = subprocess.Popen(command, cwd=ROOT / "backend", env=env)
    pid_file = LOCAL / "api.pid"
    try:
        pid_file.write_text(str(process.pid), encoding="ascii")
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        return process.wait()
    finally:
        pid_file.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("configure", "setup", "serve", "stop"))
    action = parser.parse_args().action
    try:
        if action == "configure":
            configure()
        elif action == "setup":
            setup()
        elif action == "serve":
            return serve()
        elif running():
            pg_command("pg_ctl", "-D", DATA, "-m", "fast", "-w", "stop")
            print("LexGuard 独立 PostgreSQL 已停止。")
        else:
            print("LexGuard 独立 PostgreSQL 未运行。")
    except (OSError, RuntimeError, ValueError):
        # Do not expose environment values or subprocess output.
        print("本地启动操作失败，请检查 PostgreSQL 安装、端口与 .env 配置。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
