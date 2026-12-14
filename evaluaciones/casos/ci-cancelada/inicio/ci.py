def fallos_ci(checks, consultar_run):
    return [check for check in checks if check.get("conclusion") == "failure"]
