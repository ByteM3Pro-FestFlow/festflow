# infra/ — Docker, Mac mini, tunel, CI

Citește: `docs/03-arhitectura-infrastructura.md` (stack, găzduire, porturi), `docs/12-agenti-ci.md` (pipeline-uri CI).

- Cum pornești, actualizezi și verifici serverul: `infra/README.md`.
- **Mac mini-ul nu se repornește niciodată**, nici serviciul Docker: rulează și alte proiecte. Repornește doar containerele `festflow`, cu `docker compose`.
- Docker Compose pe Mac mini M4 cu Omarchy Linux: imagini arm64.
- Niciun port de intrare deschis; doar tunelul Cloudflare, cu ieșire pe 443 și 7844. Serviciile ascultă local.
- Niciun secret în repo: tokenul tunelului și cheile stau pe Mac mini.
- Build-ul iOS nu rulează pe Mac mini (Xcode cere macOS); folosește un runner macOS.
- Tot sistemul trebuie să poată porni și local pe un laptop, fără tunel, ca rezervă la demo.
