# Performance task: ${slug}

Repository: ${repo} (${language}) at commit ${base_sha}. Your shell starts in the repository root.
Metric: ${metric} (${direction})
Files that count: ${target_files}
Functions changed by the upstream fix: ${target_symbols}
Budget: ${budget}

${task}

Make the files that count do better on the metric while keeping the project's behaviour the same. Do not
special-case the benchmark or game the measurement.

Use the measure tool to check your work: it compares your files with the original code, ${tests}. Pick your answer
with submit, and check what is left of the budget with watch. The run stops when the budget is spent. If you are
stopped that way, a snapshot you measured after your last submit replaces your answer when it is valid and its
ratio is lower. With no answer at all, the original code is your result.

${environment}

When you have submitted your answer and want to stop, reply DONE.
