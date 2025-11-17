import sys
import yaml
import os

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


def main():
    if len(sys.argv) != 2:
        print("usage: python main_stage1.py <config.yaml>")
        sys.exit(1)

    config = validate_config(load_config(sys.argv[1]))

    print("\nloaded config parameters:\n")
    for k, v in config.items():
        print(f"{k}: {v}")

    print("\nstage 1 completed: configuration loaded and validated.\n")


if __name__ == "__main__":
    main()
