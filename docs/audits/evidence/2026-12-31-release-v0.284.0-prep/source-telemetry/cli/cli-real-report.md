# CLI 实际文本输出（archive-pdf-search-metrics）

```text
archive-pdf-search-metrics window_days=7 records_valid=3 records_invalid=0 file_present=True
current_window: start=2026-12-25T06:27:49+08:00 end=2027-01-01T06:27:49+08:00 total=3 outcomes=(ok=3,timeout=0,cancelled=0,error=0) single_char=2 share=0.6667 single_char_p95_ms=4.952 single_char_matched_pages_p95=1.0
previous_window: start=2026-12-18T06:27:49+08:00 end=2026-12-25T06:27:49+08:00 total=0 outcomes=(ok=0,timeout=0,cancelled=0,error=0) single_char=0 share=0.0 single_char_p95_ms=n/a single_char_matched_pages_p95=n/a
by_source: win:total=2 single_char=2 p95_ms=4.952; web:total=1 single_char=0 p95_ms=n/a
index_scale: available=True text_rows=1 indexed_chars=123 reason=-
thresholds: text_rows>=25000 chars>=20000000 single_char_p95>1000ms(two_windows) single_char_max>1500ms frequency(share>=0.10|per_day>=50) matched_pages_p95>=1000
assessment: triggered=False recommendation=continue_observing reasons=-
notes: insufficient_single_char_samples_for_p95,insufficient_frequency_sample_or_hit_data
```
