#!/usr/bin/env python3
"""清理 Hugging Face 職缺快照，輸出單一 Parquet 檔。

需要 PyArrow（python3 -m pip install pyarrow）。使用 --help 查看路徑參數。
"""

import argparse
from array import array
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import repeat
from pathlib import Path
from tempfile import NamedTemporaryFile

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


PROJECT_DIR = Path("/Users/ziyi/bigdata_website/python_nlp")
DEFAULT_INPUT = PROJECT_DIR / "cases/bert_finetune/huggingface_rawdata"
DEFAULT_OUTPUT = (
    PROJECT_DIR
    / "1_hugginface_unique_data_have_description"
    / "huggingface_unique_jobs.parquet"
)
BATCH_SIZE = 8192
KEY_COLUMNS = ("id", "apply_url", "description_html")

# 空白、空標籤、HTML 跳脫標籤、註解和常見的無描述標記。
EMPTY_TOKEN = (
    r"(?:[\s\p{Z}\x{200b}\x{feff}]|<!--.*?-->"
    r"|<script\b[^>]*>.*?</script\s*>|<style\b[^>]*>.*?</style\s*>"
    r"|</?[a-z][^<>]*>|&lt;/?[a-z][^<>&]*?&gt;"
    r"|&(?:nbsp|NonBreakingSpace|#0*160|#x0*a0);)"
)
EMPTY_DESCRIPTION = (
    rf"(?is)\A{EMPTY_TOKEN}*(?:(?:n/a|na|null|none|nan"
    rf"|no description(?: available)?\.?){EMPTY_TOKEN}*)?\z"
)
# 有來源的圖片等媒體也可以是描述。
MEDIA_SOURCE = (
    r"""(?i)<(?:img|video|audio|source|iframe|embed)\b[^<>]*\s+src\s*=\s*"""
    r"""(?:"[^"\s]+"|'[^'\s]+'|[^\s"'=<>]+)"""
)


@dataclass(frozen=True)
class Shard:
    path: Path
    date: date
    source: str


def list_shards(input_dir):
    data_dir = input_dir / "data"
    if not data_dir.is_dir():
        data_dir = input_dir
    shards = []
    for path in data_dir.glob("date=*/source=*/**/*.parquet"):
        day, source, *_ = path.relative_to(data_dir).parts
        shards.append(Shard(path, date.fromisoformat(day[5:]), source[7:]))
    if not shards:
        raise ValueError(f"找不到 date=.../source=... 下的 Parquet 檔：{data_dir}")
    return sorted(shards, key=lambda shard: (-shard.date.toordinal(), shard.path))


def described_rows(descriptions):
    blank = pc.match_substring_regex(descriptions, EMPTY_DESCRIPTION)
    possible_media = pc.if_else(blank, descriptions, None)
    has_media = pc.match_substring_regex(possible_media, MEDIA_SOURCE)
    present = pc.or_kleene(pc.invert(blank), has_media)
    return pc.indices_nonzero(present).to_pylist()


def first_row(parents, row):
    while row != parents[row]:
        parents[row] = parents[parents[row]]
        row = parents[row]
    return row


def select_jobs(shards):
    parents = array("q")
    ids_by_source = defaultdict(dict)
    urls = {}
    removed_empty = 0
    schema = pq.read_schema(shards[0].path)
    required = set(KEY_COLUMNS)
    if not required.issubset(schema.names):
        raise ValueError(f"缺少必要欄位：{', '.join(sorted(required - set(schema.names)))}")

    for shard in shards:
        ids = ids_by_source[shard.source]
        with pq.ParquetFile(shard.path) as parquet:
            if parquet.schema_arrow != schema:
                raise ValueError(f"Parquet 欄位不一致：{shard.path}")
            for batch in parquet.iter_batches(batch_size=BATCH_SIZE, columns=KEY_COLUMNS):
                start = len(parents)
                parents.extend(repeat(-1, batch.num_rows))
                present = described_rows(batch["description_html"])
                removed_empty += batch.num_rows - len(present)
                batch_ids = batch["id"].to_pylist()
                batch_urls = batch["apply_url"].to_pylist()
                for offset in present:
                    row = start + offset
                    parents[row] = row
                    job_id = (batch_ids[offset] or "").strip()
                    url = (batch_urls[offset] or "").strip()
                    id_row = ids.setdefault(job_id, row) if job_id else row
                    url_row = urls.setdefault(url, row) if url else row
                    # 即使 ID 和網址分別連到不同列，整組也只保留最早掃到的一列。
                    id_root = first_row(parents, id_row)
                    url_root = first_row(parents, url_row)
                    chosen = min(id_root, url_root)
                    parents[id_root] = parents[url_root] = parents[row] = chosen
    return parents, removed_empty, schema


def write_jobs(shards, parents, schema, output):
    output_schema = schema.append(pa.field("date", pa.string()))
    output_schema = output_schema.append(pa.field("source", pa.string()))
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=f".{output.name}.", delete=False) as temp:
        temporary_path = Path(temp.name)

    start = 0
    written = 0
    try:
        with pq.ParquetWriter(temporary_path, output_schema, compression="zstd") as writer:
            for shard in shards:
                with pq.ParquetFile(shard.path) as parquet:
                    for batch in parquet.iter_batches(batch_size=BATCH_SIZE):
                        end = start + batch.num_rows
                        keep = [row - start for row in range(start, end) if parents[row] == row]
                        start = end
                        if not keep:
                            continue
                        rows = batch.take(pa.array(keep, type=pa.int32()))
                        rows = rows.append_column("date", pa.repeat(shard.date.isoformat(), len(keep)))
                        rows = rows.append_column("source", pa.repeat(shard.source, len(keep)))
                        writer.write_batch(rows)
                        written += len(keep)
        if start != len(parents):
            raise ValueError("寫檔時讀到的原始筆數有變動，請重新執行。")
        temporary_path.replace(output)
    finally:
        temporary_path.unlink(missing_ok=True)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT, help="原始資料根目錄")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="輸出 Parquet 路徑")
    args = parser.parse_args()
    input_dir = args.input_dir.resolve()
    output = args.output.resolve()
    if output.is_relative_to(input_dir):
        parser.error("輸出檔請放在原始資料目錄外。")

    try:
        shards = list_shards(input_dir)
        parents, removed_empty, schema = select_jobs(shards)
        written = write_jobs(shards, parents, schema, output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"清理失敗：{error}\n")
    print(f"原始資料：{len(shards)} 個檔案，共 {len(parents):,} 筆")
    print(f"移除空描述：{removed_empty:,} 筆")
    print(f"移除重複職缺：{len(parents) - removed_empty - written:,} 筆")
    print(f"保留：{written:,} 筆")
    print(f"輸出：{output}")


if __name__ == "__main__":
    main()
