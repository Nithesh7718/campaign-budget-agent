# Hardening changelog

- Input boundary. Validate CSV IDs, dates, amounts and allowed rules before loading requests. Resolve media paths centrally inside the dataset root. Preserve original CSV strings in prompts, tool interfaces and trace hashes. Risk is early rejection of malformed or incompatible releases. Covered by input boundary and release regression tests.
