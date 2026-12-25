# M48 — Post-Refactor Live Smoke Report (`127.0.0.1:8000`)

- **Credits spent:** `0.5105` cr (cap `1.00` cr).
- **Server `/api/status`:** `turn_health = {"window": 50, "turns": 4, "errors": 0, "fallbacks": 0, "error_rate": 0.0}`, `active_rooms = 1`.
- **Models snapshot:** `{"sarvam-105b-conversations": {"ewma_ms": 206, "benched": false}, "gemma4": {"ewma_ms": 181, "benched": false}}`.

| Turn | Direction | Audio (B) | `clip_EOS→Audio` / `vad` | Caption | Roman / Notes |
| :--- | :--- | :---: | :---: | :--- | :--- |
| Call 1.1 | `en-IN→kn-IN` (slow+roman) | 68838 | 677.6 / 408 ms | `ಊಟ ಮಾಡಿದ್ಯಾ ರಾಜಿ?` | Roman: `Oota kadiyya raji?` |
| Call 1.2 | `kn-IN→en-IN` | 55000 | 433.0 / 164 ms | `Yes child, I ate now.` | direct STT |
| Call 2.1 | `hi-IN→ta-IN` (`gemma4`) | 85800 | 840.7 / 435 ms | `மருமகளே நீங்க சாப்பிட்டீங்களா?` | ok |
| Call 2.2 | `ta-IN→hi-IN` (`gemma4`) | 55000 | 726.1 / 301 ms | `क्या आपने खा लिया?` | ok |

- **Call 1 memory saved:** `id=SXQpdqk` · `The caller asked Rajji if they had eaten lunch. Rajji confirmed that they had just eaten.`
