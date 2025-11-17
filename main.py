import sys
import yaml
import os
import gzip
import re
from urllib.request import urlopen
from collections import deque

REQUIRED_PARAMS = {
    "package_name": str,
    "repository_url": str,
    "test_mode": bool,
    "version": str,
    "output_image": str,
    "ascii_tree": bool,
    "max_depth": int,
    "filter_substring": str,
}


def load_config(path):
    if not os.path.exists(path):
        sys.exit(f"error: config file '{path}' not found.")
    try:
        with open(path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        sys.exit(f"yaml parse error: {e}")
    if not isinstance(config, dict):
        sys.exit("error: config file must contain a key-value dictionary.")
    return config


def validate_config(config):
    validated = {}
    for key, expected_type in REQUIRED_PARAMS.items():
        if key not in config:
            sys.exit(f"error: missing required parameter '{key}'.")
        value = config[key]
        if not isinstance(value, expected_type):
            sys.exit(
                f"error: parameter '{key}' has wrong type "
                f"(expected {expected_type.__name__}, got {type(value).__name__})."
            )
        validated[key] = value
    return validated


# 2
def fetch_packages_data(repo_url):
    if repo_url.startswith("http://") or repo_url.startswith("https://"):
        for name in ("Packages.gz", "Packages"):
            try:
                with urlopen(repo_url.rstrip("/") + "/" + name) as resp:
                    data = resp.read()
                    if name.endswith(".gz"):
                        return gzip.decompress(data).decode("utf-8", errors="ignore")
                    return data.decode("utf-8", errors="ignore")
            except Exception:
                continue
        sys.exit("error: failed to download packages or packages.gz from url.")
    else:
        if not os.path.exists(repo_url):
            sys.exit("error: repository file or directory not found.")
        if os.path.isdir(repo_url):
            for name in ("Packages", "Packages.gz"):
                path = os.path.join(repo_url, name)
                if os.path.exists(path):
                    repo_url = path
                    break
        if repo_url.endswith(".gz"):
            with gzip.open(repo_url, "rb") as f:
                return f.read().decode("utf-8", errors="ignore")
        else:
            with open(repo_url, "r", encoding="utf-8") as f:
                return f.read()


def parse_packages(content):
    entries = []
    current = {}
    for line in content.splitlines():
        if not line.strip():
            if current:
                entries.append(current)
                current = {}
            continue
        if ": " in line:
            key, val = line.split(": ", 1)
            current[key.strip()] = val.strip()
        else:
            if current:
                last_key = list(current.keys())[-1]
                current[last_key] += " " + line.strip()
    if current:
        entries.append(current)
    return entries


def find_package(entries, name, version):
    for e in entries:
        if e.get("Package") == name and (not version or e.get("Version") == version):
            return e
    return None


def extract_dependencies(entry):
    deps_raw = entry.get("Depends", "")
    if not deps_raw:
        return []
    deps = []
    parts = [p.strip() for p in deps_raw.split(",")]
    for part in parts:
        alts = [a.strip() for a in part.split("|")]
        for a in alts:
            pkg = re.match(r"^[A-Za-z0-9+.-]+", a)
            if pkg:
                deps.append(pkg.group(0))
    return deps


# 3
def parse_test_repo(path):
    if not os.path.exists(path):
        sys.exit(f"error: test file '{path}' not found.")
    graph = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                continue
            pkg, deps_str = line.split(":", 1)
            deps = [d.strip() for d in deps_str.split(",") if d.strip()]
            graph[pkg.strip()] = deps
    return graph


def bfs_dependencies(start_pkg, max_depth, filter_substring, test_mode, repo_url, version):
    graph = {}
    visited = set()
    queue = deque([(start_pkg, 0)])

    if test_mode:
        test_graph = parse_test_repo(repo_url)
        if start_pkg not in test_graph:
            sys.exit(f"error: package '{start_pkg}' not found in test repo.")
    else:
        repo_data = parse_packages(fetch_packages_data(repo_url))

    while queue:
        pkg, depth = queue.popleft()
        if pkg in visited:
            continue
        visited.add(pkg)
        if depth > max_depth:
            continue

        if test_mode:
            deps = test_graph.get(pkg, [])
        else:
            entry = find_package(repo_data, pkg, version)
            deps = extract_dependencies(entry) if entry else []

        deps = [d for d in deps if not filter_substring or filter_substring not in d]

        graph[pkg] = deps

        for dep in deps:
            if dep not in visited:
                queue.append((dep, depth + 1))

    return graph


def bfs_reverse_dependencies(start_pkg, max_depth, filter_substring, test_mode, repo_url, version):
    reverse_graph = {}
    visited = set()
    queue = deque([(start_pkg, 0)])

    if test_mode:
        test_graph = parse_test_repo(repo_url)
    else:
        repo_data = parse_packages(fetch_packages_data(repo_url))

    if test_mode:
        rev = {}
        for pkg, deps in test_graph.items():
            for d in deps:
                rev.setdefault(d, []).append(pkg)
    else:
        rev = {}
        for entry in repo_data:
            pkg = entry.get("Package")
            deps = extract_dependencies(entry)
            for d in deps:
                rev.setdefault(d, []).append(pkg)

    while queue:
        pkg, depth = queue.popleft()
        if pkg in visited:
            continue
        visited.add(pkg)
        if depth > max_depth:
            continue

        deps = rev.get(pkg, [])
        deps = [d for d in deps if not filter_substring or filter_substring not in d]

        reverse_graph[pkg] = deps

        for dep in deps:
            if dep not in visited:
                queue.append((dep, depth + 1))

    return reverse_graph


def print_graph_ascii(graph, root, indent=0, visited=None):
    if visited is None:
        visited = set()
    prefix = " " * (indent * 2)
    print(f"{prefix}{root}")
    visited.add(root)
    for dep in graph.get(root, []):
        if dep in visited:
            print(f"{prefix}  └─ {dep} (cycle)")
        else:
            print_graph_ascii(graph, dep, indent + 1, visited)


def generate_d2(graph, output_path):
    lines = ["direction: right"]

    for pkg, deps in graph.items():
        if not deps:
            lines.append(f'"{pkg}"')
        else:
            for d in deps:
                lines.append(f'"{pkg}" -> "{d}"')

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def generate_png(d2_path, png_path):
    result = os.system(f"d2 {d2_path} {png_path}")
    if result != 0:
        print("warning: failed to generate png. check d2 installation.")


def main():
    if len(sys.argv) != 2:
        print("usage: python main.py <config.yaml>")
        sys.exit(1)

    config = validate_config(load_config(sys.argv[1]))

    print("\nloaded config parameters:\n")
    for k, v in config.items():
        print(f"{k}: {v}")

    print("\n3: building dependency graph\n")

    graph = bfs_dependencies(
        config["package_name"],
        config["max_depth"],
        config["filter_substring"],
        config["test_mode"],
        config["repository_url"],
        config["version"],
    )

    print("dependency graph (bfs):")
    for pkg, deps in graph.items():
        print(f"{pkg} -> {', '.join(deps) if deps else '(no dependencies)'}")

    print("\nascii representation:\n")
    print_graph_ascii(graph, config["package_name"])

    print("\n4: reverse dependencies\n")

    reverse_graph = bfs_reverse_dependencies(
        config["package_name"],
        config["max_depth"],
        config["filter_substring"],
        config["test_mode"],
        config["repository_url"],
        config["version"],
    )

    print("reverse dependencies (bfs):")
    for pkg, deps in reverse_graph.items():
        print(f"{pkg} <- {', '.join(deps) if deps else '(no dependencies)'}")

    if config["test_mode"]:
        print("\n--- test mode demonstration (stage 4) ---\n")
        print("reverse dependencies computed successfully.\n")

    print("\n5: graph visualization\n")

    d2_path = config["output_image"] + ".d2"
    png_path = config["output_image"] + ".png"

    print(f"generating d2 file: {d2_path}")
    generate_d2(graph, d2_path)

    print(f"generating png file: {png_path}")
    generate_png(d2_path, png_path)

    if config["ascii_tree"]:
        print("\nascii dependency tree (enabled in config):\n")
        print_graph_ascii(graph, config["package_name"])
    else:
        print("\nascii tree skipped (ascii_tree = false)\n")


if __name__ == "__main__":
    main()
