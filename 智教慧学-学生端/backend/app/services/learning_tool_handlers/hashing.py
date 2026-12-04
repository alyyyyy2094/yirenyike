"""散列表演算：链地址、二次探测、双重散列和再散列。"""
from __future__ import annotations

from app.services.learning_algorithms.hash import double_hash_probe, quadratic_probe, rehash_probe


def handle(args) -> dict | None:
    if args.algorithm != "hash_trace":
        return None
    if args.hash_method is None or args.capacity is None or args.values is None:
        raise ValueError("哈希表演算需要 hash_method、capacity 和 values。")
    capacity, keys = args.capacity, args.values
    if args.hash_method == "chain":
        buckets = [[] for _ in range(capacity)]
        steps = []
        for key in keys:
            index = key % capacity
            buckets[index].insert(0, str(key))
            slots = ["→".join(bucket) or "空" for bucket in buckets]
            steps.append({
                "key": key, "index": index, "slots": slots,
                "text": f"插入 {key}：{key} mod {capacity} = {index}，头插到该槽。",
            })
        description = f"链地址法，表长 {capacity}，依次插入 {keys}，同槽使用头插。"
    elif args.hash_method in {"quadratic", "double"}:
        paths = (quadratic_probe if args.hash_method == "quadratic" else double_hash_probe)(capacity, keys)
        occupied = {}
        steps = []
        for key, path in zip(keys, paths):
            index = path[-1]
            occupied[index] = key
            slots = [str(occupied[i]) if i in occupied else "空" for i in range(capacity)]
            if args.hash_method == "quadratic":
                text = (f"插入 {key}：从 {key % capacity} 开始二次探测，路径 "
                        f"{'→'.join(map(str, path))}，写入下标 {index}。")
            else:
                step = 1 + key % (capacity - 1)
                text = (f"插入 {key}：首址 {key % capacity}，步长 {step}，路径 "
                        f"{'→'.join(map(str, path))}，写入下标 {index}。")
            steps.append({"key": key, "index": index, "path": path, "slots": slots, "text": text})
        label = "二次探测" if args.hash_method == "quadratic" else "双重散列"
        description = f"{label}，表长 {capacity}，依次插入 {keys}，空槽写「空」。"
    else:
        new_size, paths = rehash_probe(capacity, keys)
        occupied = {}
        steps = []
        for key, path in zip(keys, paths):
            index = path[-1]
            occupied[index] = key
            slots = [str(occupied[i]) if i in occupied else "空" for i in range(new_size)]
            steps.append({
                "key": key, "index": index, "path": path, "new_size": new_size, "slots": slots,
                "text": f"扩容到 {new_size}：重新插入 {key}，线性探测路径 "
                        f"{'→'.join(map(str, path))}，写入下标 {index}。",
            })
        description = f"再散列，原表长 {capacity}，扩容到 {new_size} 后重新插入 {keys}。"
    return {"algorithm": args.algorithm, "description": description, "steps": steps}
