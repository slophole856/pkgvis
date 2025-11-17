import sys
import yaml
import os
import gzip
import re
from urllib.request import urlopen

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

def fetch_packages_data(repo_url):
    if not repo_url.startswith("http://") and not repo_url.startswith("https://"):
        sys.exit("error: repository_url must be HTTP/HTTPS for stage 2.")

    for name in ("Packages.gz", "Packages"):
        try:
            with urlopen(repo_url.rstrip("/") + "/" + name) as resp:
                data = resp.read()
                if name.endswith(".gz"):
                    return gzip.decompress(data).decode("utf-8", errors="ignore")
                return data.decode("utf-8", errors="ignore")
        except Exception:
            continue

    sys.exit("error: failed to download Packages or Packages.gz from repository_url.")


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
        if e.get("Package") == name and e.get("Version") == version:
            return e
    return None


def extract_dependencies(entry):
    deps_raw = entry.get("Depends", "")
    if not deps_raw:
        return []

    deps = []
    parts = [p.strip() for p in deps_raw.split(",")]

    for part in parts:
        alt = [a.strip() for a in part.split("|")]
        for a in alt:
            pkg = re.match(r"^[A-Za-z0-9+.-]+", a)
            if pkg:
                deps.append(pkg.group(0))

    return deps

def main():
    if len(sys.argv) != 2:
        print("usage: python main_stage2.py <config.yaml>")
        sys.exit(1)

    config = validate_config(load_config(sys.argv[1]))

    print("\nloaded config parameters:\n")
    for k, v in config.items():
        print(f"{k}: {v}")

    if config["test_mode"]:
        sys.exit("error: stage 2 requires real repository_url, not test_mode=True.")

    repo_data = fetch_packages_data(config["repository_url"])
    entries = parse_packages(repo_data)

    entry = find_package(entries, config["package_name"], config["version"])
    if not entry:
        sys.exit(f"error: package '{config['package_name']}' with version '{config['version']}' not found.")

    deps = extract_dependencies(entry)

    print("direct dependencies:")
    if deps:
        for d in deps:
            print(" -", d)
    else:
        print("(no direct dependencies)")


if __name__ == "__main__":
    main()
