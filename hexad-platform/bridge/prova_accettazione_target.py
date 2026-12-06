"""
File di prova per il test di accettazione del collegamento reale
tra Antigravity (transcript.jsonl) e hexad-platform.
"""


def calcola_ripartizione_sessione(minuti_progetto_a: int, minuti_progetto_b: int) -> dict:
    totale = minuti_progetto_a + minuti_progetto_b
    return {
        "progetto_a_min": minuti_progetto_a,
        "progetto_b_min": minuti_progetto_b,
        "totale_min": totale,
        "stato": "VERIFICATO_PER_SEGMENTO",
    }


if __name__ == "__main__":
    print(calcola_ripartizione_sessione(60, 30))
