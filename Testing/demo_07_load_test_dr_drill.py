#!/usr/bin/env python3
"""Đọc báo cáo Load Test và log DR Drill đã lưu; không gọi AWS."""
import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path

CLASSES = ("class-01", "class-02", "class-03")
BUCKET = "face-attendance-images-hcmute"
RECORDS = "FaceAttendance-Records"
MARKER = "=== AFTER RESTORE - FINAL REPORT ==="

def find_load(explicit):
    paths = [Path(explicit).expanduser()] if explicit else [
        root / name for root in (Path.cwd(), Path.home())
        for name in ("load_test_result.json", "load_test_week3_result.json")
    ]
    for path in paths:
        if path.is_file():
            return path, json.loads(path.read_text(encoding="utf-8-sig"))
    raise FileNotFoundError("Thiếu JSON Load Test. Chỉ định --load-report <đường dẫn>.")

def find_dr(explicit):
    paths = [Path(explicit).expanduser()] if explicit else sorted(
        set(Path.cwd().glob("dr_drill_pitr_*.log")) | set(Path.home().glob("dr_drill_pitr_*.log")),
        key=lambda p: p.stat().st_mtime, reverse=True)
    for path in paths:
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8-sig", errors="replace")
        if MARKER in content:
            try:
                data, _ = json.JSONDecoder().raw_decode(content.rsplit(MARKER, 1)[1].lstrip())
                return path, data
            except json.JSONDecodeError:
                continue
    raise FileNotFoundError("Thiếu log DR Drill hoàn chỉnh. Chỉ định --dr-log <đường dẫn>.")

def need(condition, message):
    if not condition:
        raise ValueError(message)

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def time(v):
    result = dt.datetime.fromisoformat(v.replace("Z","+00:00"))
    need(result.tzinfo is not None, "Timestamp thiếu múi giờ.")
    return result

def latency(stats):
    values = [stats["latency_"+n+"_ms"] for n in ("min","avg","p50","p95","max")]
    need(all(number(v) and v >= 0 for v in values), "Độ trễ không hợp lệ.")
    mn,avg,p50,p95,mx = values
    need(mn<=avg<=mx and mn<=p50<=p95<=mx, "Thống kê độ trễ không nhất quán.")
    return avg,p95,mx

def load_demo(path, report):
    s, rows = report["summary"], report["details"]
    ov = s["overall"]
    need(report["bucket"]==BUCKET and report["records_table"]==RECORDS, "Báo cáo không thuộc dự án.")
    uploaded = sum(r["status"]!="upload_error" for r in rows)
    expected = sum(r["expected_count"] for r in rows)
    matched = sum(r["true_positives"] for r in rows)
    failures = sum(r["status"]!="matched" for r in rows)
    rate, window = s["throughput_images_per_min"],s["upload_window_sec"]
    need(len(rows)==ov["total_requests"] and len({r["s3_key"] for r in rows})==len(rows),"Số request/key không nhất quán.")
    need(uploaded==ov["uploaded_ok"] and uploaded>=36, "Số ảnh upload không đạt quy mô demo 36 ảnh.")
    need(set(CLASSES)<=set(s["classes"]) and s["concurrent_classes"]>=3 and set(CLASSES)<=set(r["class_id"] for r in rows), "Chưa đủ ba lớp đồng thời.")
    need(number(window) and 0<window<=60 and number(rate) and rate>=30 and abs(uploaded/window*60-rate)<0.2 and s["meets_rate_requirement"] is True, "Không đạt hoặc sai cách tính thông lượng.")
    need(expected>0 and 0<=matched<=expected and expected==ov["expected_faces"] and matched==ov["true_positives"] and failures==ov["failed_or_timeout"] and abs(matched/expected*100-ov["accuracy_pct"])<0.011, "Số liệu nhận diện không nhất quán.")
    avg,p95,mx=latency(ov)
    print(f"Nguồn kết quả: {path}")
    print(f"Thời điểm kiểm thử: {report.get('started_at_utc','Không ghi nhận')}")
    print(f"Số lớp đồng thời: {s['concurrent_classes']}")
    print(f"Ảnh tải lên thành công: {uploaded}/{len(rows)}")
    print(f"Thời gian tải ảnh: {window:.2f} giây")
    print(f"Thông lượng: {rate:.2f} ảnh/phút (yêu cầu: tối thiểu 30)")
    print(f"Tỷ lệ nhận diện đúng theo tập kỳ vọng: {matched}/{expected} ({ov['accuracy_pct']:.2f}%)")
    print(f"Không đạt hoặc quá thời gian: {failures}")
    print(f"Độ trễ trung bình: {avg:.1f} ms | P95: {p95:.1f} ms | Max: {mx:.1f} ms")
    print("\nKết quả từng lớp:")
    total=0
    for cid in CLASSES:
        c=s["per_class"][cid]
        subset=[r for r in rows if r["class_id"]==cid]
        count=c["total_requests"]
        need(len(subset)==count and count>0, f"Số request không khớp: {cid}")
        need(number(c["accuracy_pct"]) and 0<=c["accuracy_pct"]<=100, f"Tỷ lệ sai: {cid}")
        a,p,m=latency(c)
        total+=count
        print(f"  {cid}: {count} ảnh | {c['accuracy_pct']:.2f}% | Trung bình {a:.1f} ms | P95 {p:.1f} ms | Lỗi {c['failed_or_timeout']}")
    need(total==len(rows), "Tổng request ba lớp không khớp.")
    return failures==0 and matched==expected

def dr_demo(path,d):
    need(d.get("source_table")==RECORDS and d.get("restored_table")==RECORDS+"-Restored","Tên bảng DR không khớp.")
    n=d["before_delete_count"]
    need(n>0 and n==d["restored_count"]==d["exactly_matching_items"] and d["match_percent"]==100.0 and all(d[k]==0 for k in ("missing_items","extra_items","different_items")), "Dữ liệu phục hồi không khớp.")
    need(d["synthetic_marker_restored"] is True and d["original_records_unchanged"] is True and d["original_count_before_marker"]==d["after_delete_count"]==n-1,"Kiểm chứng bản ghi thử hoặc dữ liệu gốc không đạt.")
    t0,td,ts,ta=map(lambda k:time(d[k]), ("T0","T_delete","T_start","T_active_verified"))
    rpo=(td-t0).total_seconds()
    rto=(ta-ts).total_seconds()
    need(t0<=td<=ts<=ta and 0<=rpo<60 and rto>0 and abs(rpo-d["RPO_seconds"])<0.01 and abs(rto-d["RTO_seconds"])<0.01,"Số liệu thời gian DR không nhất quán.")
    print(f"Nguồn kết quả: {path}")
    print(f"Thời điểm phục hồi: {d['T_active_verified']}")
    print(f"Dữ liệu ban đầu (không gồm bản ghi thử): {d['original_count_before_marker']} bản ghi")
    print(f"Bản ghi phục hồi chính xác: {d['exactly_matching_items']}/{n}")
    print(f"Tỷ lệ phục hồi: {d['match_percent']:.2f}%")
    print(f"Bản ghi thiếu: {d['missing_items']} | Thừa: {d['extra_items']} | Khác biệt: {d['different_items']}")
    print(f"RPO: {rpo:.2f} giây")
    print(f"RTO: {rto:.2f} giây")
    print("Dữ liệu gốc không thay đổi: Có")
    print("Bản ghi thử được phục hồi: Có")
    return d.get("result")=="PASS"

def main():
    p=argparse.ArgumentParser(description="Trình bày kết quả kiểm thử tải và DR Drill từ minh chứng đã lưu.")
    p.add_argument("--load-report",help="File JSON Load Test")
    p.add_argument("--dr-log",help="File log DR Drill hoàn chỉnh")
    a=p.parse_args()
    results=[]
    print("KẾT QUẢ LOAD TEST VÀ DR DRILL")
    print("Đọc minh chứng lịch sử; không chạy lại kiểm thử hoặc phục hồi.")
    for label, loader, path, demo in (
        ("TC01 - Kiểm thử tải ba lớp",find_load,a.load_report,load_demo),
        ("TC02 - Diễn tập phục hồi PITR",find_dr,a.dr_log,dr_demo)):
        print(f"\n{label}")
        try:
            ok=bool(demo(*loader(path)))
            status="PASS" if ok else "FAIL"
        except FileNotFoundError as exc:
            print(f"  {exc}")
            status="BLOCKED"
        except Exception as exc:
            print(f"  Không đạt hoặc không xác minh được: {exc}")
            status="FAIL"
        print(f"Kết quả: {status}")
        results.append((label,status))
    n=sum(status=="PASS" for _,status in results)
    print("\nTỔNG HỢP KẾT QUẢ")
    for name,status in results:
        print(f"[{status}] {name}")
    print(f"Tổng: {len(results)} | PASS: {n} | FAIL: {sum(s=='FAIL' for _,s in results)} | BLOCKED: {sum(s=='BLOCKED' for _,s in results)}")
    print("Kết luận:", "Hai báo cáo lịch sử đạt các điều kiện kiểm tra." if n==len(results) else "Cần bổ sung hoặc kiểm tra lại minh chứng.")
    print("Không gọi AWS; không tải ảnh, không xóa và không phục hồi dữ liệu.")
    return 0 if n==len(results) else 1

if __name__=="__main__":
    sys.exit(main())
