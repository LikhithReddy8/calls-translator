# M75: "Wait if the speaker keeps talking" (FRAGMENT_HOLD_ON_RESUME), live A/B

Same 5 committed clips, live Sarvam, two servers: :8000 with the setting OFF (today), :8001 with it ON.
Raw data: `evals/m75_off.json`, `evals/m75_on.json`. Cost 1.30 credits.

| Clip | OFF: what the listener got | ON: what the listener got |
|---|---|---|
| mr→en, 400 ms pause after 2 words | "You in the morning," (2 of 11 words) | "You in the morning, dolo 650 and take a 500 milligram tablet." |
| kn→en (no punctuation) | "Yes child, I just ate, BP is good." | same |
| hi→en (no punctuation) | "Papa, my BP is 130 by 85." | same |
| te→en | "Take 5 ml of syrup in the morning." | same |
| ta→hi (ends with ?) | "कन्ना, ईगोस्प्रिन् 75 मिलीग्राम खा लिया?" | same |

Start of translated audio after the clip ends, OFF vs ON: kn 635→521 ms, hi 468→456, te 434→442, ta 826→959.
The ta clip ends with "?" so the hold never applies to it; its +133 ms is run-to-run noise, which bounds the
noise level. No measurable latency cost on complete sentences at n=1.

**Recommendation:** turn it ON. It fixes the split-sentence case (the whole dose instruction now reaches the
listener) with no measured cost. Left OFF pending the owner's decision. n=1 per clip.
