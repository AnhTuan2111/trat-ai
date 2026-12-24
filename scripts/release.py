"""Phát hành một phiên bản model trat-* lên máy chủ: chép model vào model/releases/ và ghi model/releases.json (issue #9).

    # phát hành bản mới, chép hai thư mục model từ máy train lên máy chủ qua SSH, rồi cho chạy ngay
    python -m scripts.release trat-extract v5 --path type=model/doc/type-v5 --path fields=model/doc/fields-v5 \\
        --notes "Train lại trên ..." --bench experiments/scores/doc_bench.json --bench-label v5 \\
        --kube <namespace>

    # quay lại bản cũ
    python -m scripts.release trat-extract v4 --activate-only --kube <namespace>

--path tên=nguồn chép tệp hay thư mục nguồn ở máy này vào model/releases/<model>/<phiên bản>/<tên>. --link tên=đường
dẫn ghi một đường dẫn đã có sẵn trên máy chủ (tính từ model/), không chép gì, dùng khi hai model chung một thư mục
hay khi đăng ký model đã nằm sẵn trên máy chủ. --kube <namespace> làm trong pod của Deployment trat bằng kubectl exec
(deploy/k8s/trat.yaml), với --root mặc định /app; kubectl dùng kubeconfig đang chọn ở máy này. --host <user>@<máy chủ>
làm qua SSH trên một máy chạy deploy/compose.yaml, với --root là thư mục stack. Không có cả hai thì làm trên chính máy
này, với --root là thư mục repo (mặc định thư mục hiện tại).

Tên phần model mà máy chủ đọc: trat-extract cần type và fields, trat-classify cần type, trat-ocr cần recognizer (tệp
.pth của VietOCR), trat-sign-layout cần zones (tệp .pt của trat.signnet) và initial (tệp .pkl của
scripts.train_initial). --bench lấy điểm của nhãn --bench-label trong tệp kết quả scripts.bench_doc để trang Model hiện.
Model có điểm không theo dạng bench_doc (trat-ocr, trat-classify) thì dùng --scores: tệp json là danh sách dòng {name,
value, detail}, value là tỉ lệ 0-1 và cao là tốt (issue #20). Chỉ có --scores mà phiên bản đã có thì chỉ gắn điểm, giữ
nguyên đường dẫn, ngày và bản đang chạy:

    python -m scripts.release trat-ocr v3 --scores experiments/scores/ocr_scores_v3.json --kube <namespace>

Phát hành thiếu cả --bench lẫn --scores thì script dừng trước khi chép gì; --activate-only cũng dừng nếu bản đó chưa
có số đo (issue #22).

Máy chủ đọc lại releases.json ở request sau, không cần restart.

Xong việc, script so bản đang chạy với bảng tình trạng trong docs/vision.md (issue #60): dòng nào ghi `trat-xxx` vN
khác bản vừa cho chạy thì in ra để sửa trong cùng lượt làm việc.

Chạy từ Git Bash trên Windows thì đặt MSYS_NO_PATHCONV=1, không thì Git Bash đổi --root /home/... thành đường dẫn
Windows trước khi Python nhận được.
"""
import argparse
import datetime
import json
import re
import shlex
import subprocess
import tarfile
import tempfile
from pathlib import Path


def remote(host: str, command: str, data: bytes | None = None) -> bytes:
    """Chạy lệnh shell trên máy chủ: host là <user>@<máy> thì qua SSH, là kube:<namespace> thì trong pod của Deployment
    trat bằng kubectl exec."""
    if host.startswith("kube:"):
        argv = ["kubectl", "-n", host.removeprefix("kube:"), "exec", "-i", "deployment/trat", "-c", "app", "--",
                "sh", "-c", command]
    else:
        argv = ["ssh", host, command]
    result = subprocess.run(argv, input=data, capture_output=True)
    if result.returncode:
        raise SystemExit(f"lỗi trên máy chủ: {command}\n{result.stderr.decode(errors='replace')}")
    return result.stdout


def read_releases(host: str | None, model_dir: str) -> dict:
    path = f"{model_dir}/releases.json"
    if host:
        text = remote(host, f"cat {shlex.quote(path)} 2>/dev/null || true").decode()
    else:
        text = Path(path).read_text(encoding="utf-8") if Path(path).exists() else ""
    return json.loads(text) if text.strip() else {"models": {}}


def write_releases(host: str | None, model_dir: str, data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=1).encode()
    path = f"{model_dir}/releases.json"
    if host:
        # ghi ra tệp tạm rồi đổi tên, để máy chủ không đọc phải tệp ghi dở
        remote(host, f"cat > {shlex.quote(path + '.tmp')} && mv {shlex.quote(path + '.tmp')} {shlex.quote(path)}", text)
    else:
        Path(path + ".tmp").write_bytes(text)
        Path(path + ".tmp").replace(path)


def missing(host: str | None, model_dir: str, paths: dict[str, str]) -> list[str]:
    """Các đường dẫn của một phiên bản không còn trên máy chủ. Bản cũ có thể đã bị xoá cho đỡ chật ổ (24/12/2026 xoá trat-extract v1,
    trat-ocr v2 tới v8, trat-sign-layout v3 tới v5) mà releases.json vẫn giữ dòng của nó để trang Model so điểm."""
    if not host:
        return [path for path in paths.values() if not (Path(model_dir) / path).exists()]
    checks = "; ".join(f"[ -e {shlex.quote(f'{model_dir}/{path}')} ] || echo {shlex.quote(path)}" for path in paths.values())
    return remote(host, f"{checks or 'true'}; true").decode().split()


def copy(host: str | None, source: Path, model_dir: str, target: str) -> None:
    """Chép tệp hay thư mục nguồn thành model/<target>, đóng gói tar để một lệnh SSH chép xong cả thư mục."""
    with tempfile.TemporaryFile() as buffer:
        with tarfile.open(fileobj=buffer, mode="w") as tar:
            tar.add(source, arcname=Path(target).name)
        buffer.seek(0)
        parent = f"{model_dir}/{Path(target).parent.as_posix()}"
        command = f"mkdir -p {shlex.quote(parent)} && tar -C {shlex.quote(parent)} -xf -"
        if host:
            remote(host, command, buffer.read())
        else:
            Path(parent).mkdir(parents=True, exist_ok=True)
            with tarfile.open(fileobj=buffer) as tar:
                tar.extractall(parent, filter="data")


def pairs(items: list[str]) -> dict[str, str]:
    out = {}
    for item in items:
        name, _, value = item.partition("=")
        if not name or not value:
            raise SystemExit(f"cần dạng tên=đường dẫn: {item}")
        out[name] = value
    return out


def read_scores(path: Path) -> list[dict]:
    """Các dòng điểm {name, value, detail}, value là tỉ lệ 0-1; sai dạng thì dừng trước khi ghi gì lên máy chủ."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise SystemExit(f"{path}: cần danh sách các dòng điểm, không rỗng")
    for row in rows:
        ok = (isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("detail"), str)
              and isinstance(row.get("value"), (int, float)) and 0 <= row["value"] <= 1)
        if not ok:
            raise SystemExit(f"{path}: dòng sai dạng {row!r}; cần name, detail là chuỗi và value trong khoảng 0-1")
    return rows


VISION = Path(__file__).resolve().parent.parent / "docs" / "vision.md"


def stale_vision_lines(model: str, active: str, path: Path = VISION) -> list[str] | None:
    """Các dòng của docs/vision.md ghi `model` vN mà N khác bản đang chạy; None khi tệp không ghi bản nào của model.

    Bảng tình trạng là chỗ duy nhất ghi bản đang chạy (AGENTS.md), nên phát hành mà quên sửa nó thì người đọc tài liệu
    sẽ thấy bản cũ. Không có tệp (chạy script từ một bản chép không kèm docs/) thì trả danh sách rỗng.
    """
    if not path.exists():
        return []
    pattern = re.compile(rf"`{re.escape(model)}` (v[0-9][0-9.]*)")
    found, stale = False, []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for match in pattern.finditer(line):
            found = True
            if match.group(1) != active:
                stale.append(f"  dòng {number}: ...{line[max(0, match.start() - 30):match.end() + 50]}...")
    return stale if found else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("version")
    parser.add_argument("--path", action="append", default=[], help="tên=tệp hay thư mục ở máy này, chép lên máy chủ")
    parser.add_argument("--link", action="append", default=[], help="tên=đường dẫn có sẵn trên máy chủ, tính từ model/")
    parser.add_argument("--notes", default="")
    parser.add_argument("--date", default=datetime.date.today().isoformat())
    parser.add_argument("--bench", type=Path, help="tệp kết quả của scripts.bench_doc")
    parser.add_argument("--bench-label", help="nhãn model trong tệp đó, ví dụ v5")
    parser.add_argument("--scores", type=Path, help="tệp json các dòng {name, value, detail}, value 0-1, cao là tốt")
    parser.add_argument("--kube", metavar="NAMESPACE", help="làm trong pod của Deployment trat ở namespace này")
    parser.add_argument("--host", help="<user>@<máy chủ> chạy compose, qua SSH; bỏ trống cả --kube thì làm ở máy này")
    parser.add_argument("--root", help="thư mục chứa model/: /app với --kube, thư mục stack với --host, mặc định .")
    parser.add_argument("--no-activate", action="store_true", help="thêm phiên bản nhưng chưa cho chạy")
    parser.add_argument("--activate-only", action="store_true", help="chỉ đổi phiên bản đang chạy")
    args = parser.parse_args()
    if args.kube and args.host:
        raise SystemExit("chỉ dùng một trong --kube, --host")
    if args.kube:
        args.host = f"kube:{args.kube}"
    root = args.root or ("/app" if args.kube else ".")
    model_dir = f"{root.rstrip('/')}/model"
    data = read_releases(args.host, model_dir)
    entry = data.setdefault("models", {}).setdefault(args.model, {"active": None, "versions": []})

    scores = read_scores(args.scores) if args.scores else None
    existing = next((v for v in entry["versions"] if v["version"] == args.version), None)
    # không phát hành, không cho chạy bản không có số đo (issue #22): trang Model sẽ trống mà không ai biết bản
    # đó tốt hơn hay kém hơn bản cũ. Kiểm trước khi chép model lên máy chủ.
    if not args.activate_only and not args.bench and scores is None:
        raise SystemExit(f"{args.model} {args.version}: thiếu số đo. Gắn --bench (kèm --bench-label) hay --scores khi phát hành.")
    if args.activate_only:
        if not existing:
            raise SystemExit(f"{args.model} chưa có phiên bản {args.version}")
        if not existing.get("bench") and not existing.get("scores"):
            raise SystemExit(f"{args.model} {args.version} chưa có số đo; gắn trước bằng --scores rồi mới cho chạy.")
        lost = missing(args.host, model_dir, existing.get("paths") or {})
        if lost:
            raise SystemExit(f"{args.model} {args.version} không còn tệp model để chạy: {', '.join(lost)}")
        entry["active"] = args.version
    elif scores is not None and existing and not args.path and not args.link:
        # chỉ gắn điểm cho bản đã phát hành: giữ đường dẫn, ngày, bản đang chạy
        existing["scores"] = scores
    else:
        paths = pairs(args.link)
        for name, source in pairs(args.path).items():
            source_path = Path(source)
            if not source_path.exists():
                raise SystemExit(f"không có {source}")
            target = f"releases/{args.model}/{args.version}/{name}{source_path.suffix if source_path.is_file() else ''}"
            print(f"chép {source} lên model/{target}")
            copy(args.host, source_path, model_dir, target)
            paths[name] = target
        version = {"version": args.version, "date": args.date, "notes": args.notes, "paths": paths}
        if args.bench:
            bench = json.loads(args.bench.read_text(encoding="utf-8"))["scores"]
            if args.bench_label not in bench:
                raise SystemExit(f"{args.bench} không có nhãn {args.bench_label}; có: {', '.join(bench)}")
            version["bench"] = bench[args.bench_label]
        if scores is not None:
            version["scores"] = scores
        entry["versions"] = [v for v in entry["versions"] if v["version"] != args.version] + [version]
        entry["versions"].sort(key=lambda v: v["date"], reverse=True)
        if not args.no_activate:
            entry["active"] = args.version
    write_releases(args.host, model_dir, data)
    print(f"{args.model}: đang chạy {entry['active']}, có {', '.join(v['version'] for v in entry['versions'])}")
    if entry["active"]:
        stale = stale_vision_lines(args.model, entry["active"])
        if stale is None:
            print(f"\nCẦN SỬA docs/vision.md: bảng tình trạng chưa ghi `{args.model}` {entry['active']}.")
        elif stale:
            print(f"\nCẦN SỬA docs/vision.md: bản đang chạy là {entry['active']} mà các dòng sau ghi bản khác"
                  " (sửa cả ngày ở đầu cột Tình trạng):")
            print("\n".join(stale))


if __name__ == "__main__":
    main()
