# contracts/ — sursa unică de adevăr

Citește: `docs/03-arhitectura-infrastructura.md` (stack), `docs/12-agenti-ci.md`, secțiunea „De ce nu se strică în paralel”.

- OpenAPI pentru API, JSON Schema pentru evenimentele de locație și citirile senzorilor, schemele uneltelor MCP.
- Clienții Swift și TypeScript se generează de aici.
- O schimbare de contract este un PR separat direct în `main`, unul singur deschis la un moment dat. Schimbările incompatibile se semnalează în CI.
- Orice task de aici este complex (Fable).
