"""In phiên bản model trat-* đang chạy trên máy chủ, đọc thẳng releases.json ở đó.

    python -m scripts.live_models --kube trat
    python -m scripts.live_models --host user@may-chu --root /srv/trat

Tệp `model/releases.json` ở máy cá nhân chỉ ghi các bản đã phát hành từ chính máy này, nên nó lạc hậu so với máy chủ.
Trước khi train tiếp, so model hay viết câu "bản production" thì chạy lệnh này để lấy bản thật.
"""
import argparse

from scripts.release import read_releases


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kube", metavar="NAMESPACE", help="đọc trong pod của Deployment trat ở namespace này")
    parser.add_argument("--host", help="<user>@<máy chủ> chạy compose, qua SSH")
    parser.add_argument("--root", help="thư mục chứa model/: /app với --kube, thư mục stack với --host, mặc định .")
    parser.add_argument("--all", action="store_true", help="in mọi phiên bản, không chỉ bản đang chạy")
    args = parser.parse_args()

    if args.kube and args.host:
        raise SystemExit("chọn một trong --kube và --host")
    host = f"kube:{args.kube}" if args.kube else args.host
    root = args.root or ("/app" if args.kube else ".")
    data = read_releases(host, f"{root}/model")

    where = args.kube or args.host or "máy này"
    print(f"{where}: {root}/model/releases.json")
    for name, entry in sorted(data.get("models", {}).items()):
        active = entry.get("active")
        for version in sorted(entry.get("versions", []), key=lambda v: v.get("date", "")):
            if not args.all and version["version"] != active:
                continue
            mark = "*" if version["version"] == active else " "
            paths = ", ".join(f"{k}={v}" for k, v in version.get("paths", {}).items())
            print(f"{mark} {name:18} {version['version']:5} {version.get('date', ''):10} {paths}")


if __name__ == "__main__":
    main()
