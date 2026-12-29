# Anonymous supplementary code repository

This repository is supplementary material for the paper on an evidence-resolution Agent system for foreign-trade orders and multi-source business evidence.

## Synthetic demonstration dataset

Every file under data/ is explicitly labeled synthetic demonstration dataset. The ten records are small teaching examples covering complete evidence, missing fields, version conflict, quantity conflict, SKU mismatch, unreadable evidence, retrieval noise, and parent-child order confusion. They are not the paper's 120-case rule-control input and are not the 12-case real-LLM smoke-test input. The paper's 120 and 12 cases are controlled de-identified/synthetic research data constructed from real workflow and field structures, with no real order originals, email bodies, or attachments delivered to the paper. The ten records must not be used to support accuracy, significance, or model-performance claims.

## Contents

- data/synthetic_demonstration_cases.json contains 10 labeled demonstration cases.
- schema/case_schema.json documents the fields.
- src/run_demo.py performs a deterministic, read-only status summary.
- config/example_config.json shows the abstract run contract.
- output/example_output.json records the expected demonstration output.

The example uses no network, credentials, order database, mail, or original attachments. It is a format demonstration only. The paper's real smoke-test evidence remains in the submitted audit materials.

## Run

python src/run_demo.py --input data/synthetic_demonstration_cases.json --output output/example_output.json

Expected output contains counts for the demonstration labels. It is not an experiment result.

## License and use

See LICENSE.txt. Synthetic demonstration data is released for reproducibility of the file format and read-only example code.
