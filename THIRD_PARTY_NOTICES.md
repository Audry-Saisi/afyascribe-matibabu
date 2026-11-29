# Third-party notices

AfyaScribe (Matibabu) includes code adapted from the following open-source project.

## ClinNote AI

- Source: https://github.com/Guembri01/clinnote-ai
- Author: Bilel Guembri
- License: MIT

### Files in AfyaScribe adapted from ClinNote AI

| AfyaScribe file | Adapted from (ClinNote AI) |
|---|---|
| `backend/afyascribe/medical_vocab.py` | `backend/app/utils/medical_vocab.py` |
| `backend/afyascribe/templates_lib.py` (section guidance text) | `backend/app/utils/specialty_templates.py` |
| `frontend/js/recorder.js` (microphone + audio helpers) | `frontend/src/utils/audioUtils.ts`, `frontend/src/hooks/useRecording.ts` |

The overall idea of splitting note generation into short single-purpose AI stages
also comes from ClinNote AI. All other code in AfyaScribe was written for this project.

### License text (ClinNote AI)

```
MIT License

Copyright (c) 2026 Bilel Guembri

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
