# -*- coding: utf-8 -*-
"""Exemplo de leitura dos parametros CSV no contexto de um ticket."""
import csv
import os
import shlex


def main():
    context_file = os.environ["SSS_CONTEXT_FILE"]
    with open(context_file, encoding="utf-8") as handle:
        for line in handle:
            key, separator, value = line.partition("=")
            if separator and key == "SSS_PARAMS_CSV":
                csv_path = shlex.split(value)[0]
                break
        else:
            raise ValueError("SSS_PARAMS_CSV ausente no contexto")
    with open(csv_path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            print(row["group_code"], row["sort_order"], row["val_01"])


if __name__ == "__main__":
    main()
