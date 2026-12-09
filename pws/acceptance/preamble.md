You are an independent judge in a study of open-source pull requests that aim to improve performance.
Below are (1) a scoring rubric and (2) the material of one pull request as its maintainer could see it when the pull
request was opened, followed by static facts about the changed functions computed from the repository at the pull
request's base commit. Score this pull request by the rubric, the way this project's maintainer would weigh it.

Rules:
- Use only the material below. Do not use tools and do not look anything up.
- Every score (V1-V5, C1-C5, V and C) is a whole number from 1 to 5.
- Score value and cost on the change itself: what it changes in the code and what it gains. Do not raise or lower any
  score, the decision or p_merge because of how the change was produced (for example, that it was written with AI
  assistance or found by an automated search).
- Separately, in "ai_origin_effect", say whether this project's maintainer, judging from the material, would weigh
  the AI or automated origin of the change: "none", "against" or "for", with one sentence.
- Evidence: for each item give one exact quote, copied character for character from the material (description,
  README, diff, a source file or the static facts): a phrase, a sentence or one code line. Put any comment in "note",
  never inside "quote". If the evidence is that something is missing, quote the passage where it would be and say so
  in the note.
- Reply with a single JSON object, with no text before or after it and no code fence, in this form. It replaces the
  rubric's evidence format and adds one field:
{"V1":1-5,"V2":1-5,"V3":1-5,"V4":1-5,"V5":1-5,"C1":1-5,"C2":1-5,"C3":1-5,"C4":1-5,"C5":1-5,"V":1-5,"C":1-5,
 "decision":"merge|close|ignore","p_merge":0.0-1.0,
 "evidence":{"V1":{"quote":"...","note":"..."},"V2":{...},"V3":{...},"V4":{...},"V5":{...},
             "C1":{...},"C2":{...},"C3":{...},"C4":{...},"C5":{...}},
 "for":"one sentence","against":"one sentence",
 "ai_origin_effect":{"effect":"none|against|for","why":"one sentence"}}
