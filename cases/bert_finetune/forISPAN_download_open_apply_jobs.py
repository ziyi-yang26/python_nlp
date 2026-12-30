# 安裝套件 huggingface_hub
# python -m pip install --user huggingface_hub
# 確認 Python 可以匯入套件並顯示版本：
# python -c "import huggingface_hub; print(huggingface_hub.__version__)"

from os import SEEK_END # seek_end 是用來在檔案中從尾端開始尋找的常數，通常用於檔案操作中。
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download
from huggingface_hub.hf_api import RepoFile, RepoFolder


REPO_ID = "edwarddgao/open-apply-jobs"
DATES = ("2026-12-10", "2026-12-20", "2026-11-30")
DESTINATION = Path(__file__).resolve().parent / "huggingface_rawdata"


def main():
    print(f"下載位置：{DESTINATION}", flush=True)
    api = HfApi(token=False)
    revision = api.repo_info(REPO_ID, repo_type="dataset").sha # 獲取指定資料集的最新修訂版本的 SHA 值。
    folders = {
        entry.path
        for entry in api.list_repo_tree(
            REPO_ID, path_in_repo="data", repo_type="dataset", revision=revision
        ) # 列出指定資料集在 "data" 目錄下的所有檔案和資料夾，並將其路徑存入集合中。
        if isinstance(entry, RepoFolder)
    }

    files_by_date = {}
    missing_dates = []
    for date in DATES:
        folder = f"data/date={date}"
        if folder not in folders:
            print(f"{date}：上游沒有這個日期的目錄。", flush=True)
            missing_dates.append(date)
            continue

        files = [
            entry
            for entry in api.list_repo_tree(
                REPO_ID,
                path_in_repo=folder,
                recursive=True,
                repo_type="dataset",
                revision=revision,
            )
            if isinstance(entry, RepoFile) and entry.path.endswith(".parquet")
        ]
        if not files:
            print(f"{date}：上游目錄沒有 Parquet 檔。", flush=True)
            missing_dates.append(date)
            continue
        files_by_date[date] = files

    if missing_dates:
        print("最近可用日期：", sorted(f[10:] for f in folders if f.startswith("data/date="))[-10:])
    if not files_by_date:
        return 1

    snapshot_download(
        REPO_ID,
        repo_type="dataset",
        revision=revision,
        allow_patterns=[file.path for files in files_by_date.values() for file in files],
        local_dir=DESTINATION,
        token=False,
    )

    for date, files in files_by_date.items():
        for file in files:
            path = DESTINATION / file.path
            if path.stat().st_size != file.size:
                raise RuntimeError(f"檔案大小與上游不符：{path}")
            with path.open("rb") as parquet:
                header = parquet.read(4)
                parquet.seek(-4, SEEK_END)
                if header != b"PAR1" or parquet.read(4) != b"PAR1":
                    raise RuntimeError(f"Parquet 檔頭或檔尾不符：{path}")
        size = sum(file.size for file in files)
        print(f"{date}：已驗證 {len(files)} 個 Parquet 檔，共 {size:,} bytes。")

    return int(bool(missing_dates))


if __name__ == "__main__":
    raise SystemExit(main())
