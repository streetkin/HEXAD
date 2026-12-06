# HEXAD & Six Engines — Guida all'Identità Visiva (`brand_identity_v1`)

Guida operativa per l'utilizzo dei marchi **HEXAD** (marchio principale) e dei sei motori cibernetici (**OCULUS**, **CORIS**, **ANIMA**, **MNEME**, **DEMON**, **PEIRA**).

> **Nota importante**: Il presente pacchetto definisce esclusivamente gli asset grafici e tecnici dell'identità visiva. **Non è stata effettuata alcuna verifica legale o di disponibilità del marchio (trademark search/clearance).**

---

## 1. Direzione Visiva e Geometria Costruttiva

Lo stile è **elegante, essenziale e autorevole**, privo di decorazioni barocche, corone, bagliori neon o gradienti metallici. Ogni simbolo è costruito su griglia isometrica/angolare tramite nastri geometrici continui, pieghe nette e spazi negativi calibrati:

| Marchio | Ruolo | Forma approvata |
| :--- | :--- | :--- |
| **HEXAD** | Marchio principale | Esagono intrecciato a tre nastri isometrici con tagli negativi a `30°` |
| **OCULUS** | Motore percettivo e foveale | Occhio geometrico esagonale con fessura orizzontale e pupilla in spazio negativo |
| **CORIS** | Motore omeostatico | Cuore geometrico sfaccettato con camera interna a V e pieghe simmetriche |
| **ANIMA** | Motore decisionale | Tre percorsi isometrici a `120°` che convergono verso il centro |
| **MNEME** | Motore della memoria | Strati geometrici annidati della memoria in cornice esagonale |
| **DEMON** | Motore di confine / gate | Portale o varco monumentale con architrave a cuspide e pilastri verticali |
| **PEIRA** | Motore di prova fisica | Parentesi angolari simmetriche `<` `>` con losanga centrale `◆` |

---

## 2. Palette Cromatica

| Nome Colore | Codice HEX | RGB | Utilizzo |
| :--- | :--- | :--- | :--- |
| **Rosso Imperiale** | `#B31B35` | `rgb(179, 27, 53)` | Faccette primarie illuminate dei simboli |
| **Bordeaux** | `#74152A` | `rgb(116, 21, 42)` | Faccette in ombra / pieghe strutturali dei simboli |
| **Cremisi Intermedio** | `#96182F` | `rgb(150, 24, 47)` | Terzo piano intermedio nei simboli a tre livelli di piega (`HEXAD`, `CORIS`, `PEIRA`), come nella tavola approvata |
| **Grafite Scuro** | `#101013` | `rgb(16, 16, 19)` | Sfondo primario scuro, tipografia su fondo chiaro e versione monocromatica nera (`mono_black`) |
| **Bianco Caldo** | `#F4F1EC` | `rgb(244, 241, 236)` | Tipografia su fondo scuro, sfondo primario chiaro e versione monocromatica bianca (`mono_white`) |

---

## 3. Tipografia e Licenza Font

- **Famiglia tipografica**: **Montserrat Bold** (`700`), disegnata da Julieta Ulanovsky, Sol Matas, Juan Pablo del Peral, Jacques Le Bailly.
- **File font incluso**: `fonts/Montserrat-Bold.ttf`.
- **Licenza**: **SIL Open Font License 1.1 (OFL-1.1)** — libera per uso commerciale e non commerciale, distribuzione e modifica (testo integrale in `fonts/OFL.txt` e `fonts/FONT_AND_LICENSE.md`).
- **Impostazione delle scritte**:
  - Tutte le scritte sono in **MAIUSCOLO** (`HEXAD`, `OCULUS`, `CORIS`, `ANIMA`, `MNEME`, `DEMON`, `PEIRA`) con spaziatura (tracking) ampia (`+0.26em` – `+0.30em`).
  - Nelle versioni di distribuzione (`svg_distribution/`), tutte le scritte sono **convertite in tracciati vettoriali (`<path>`)** estratti direttamente dalla tabella TrueType `glyf` di `Montserrat-Bold.ttf`, garantendo resa identica su qualsiasi sistema anche senza il font installato.
  - Nelle versioni sorgente modificabili (`svg_editable_sources/`), le scritte sono mantenute come elementi `<text>` editabili collegati a `fonts/Montserrat-Bold.ttf`.

---

## 4. Margini di Rispetto (Clear Space) e Proporzioni Ottiche

- **Unità di misura base ($U$)**:
  - Per i simboli autonomi (`viewBox="0 0 200 200"`), l'unità di rispetto $U$ è pari allo **spessore del nastro geometrico** ($\approx 12\%$ del lato del `viewBox`, ovvero `24` unità su `200`).
  - Ogni simbolo autonomo mantiene un margine interno minimo integrato di almeno `22` unità per lato dentro il `viewBox 200x200` (nessun vertice tocca i bordi).
  - Nell'impaginazione esterna, lasciare attorno al simbolo o alla composizione una zona libera (**clear space**) pari ad almeno **$0.25 \times H_{\text{simbolo}}$** su tutti e quattro i lati, priva di testi, bordi o altri elementi grafici.
- **Coerenza ottica tra i sei motori**:
  - I sei motori (`OCULUS`, `CORIS`, `ANIMA`, `MNEME`, `DEMON`, `PEIRA`) sono calibrati sul medesimo peso visivo all'interno della griglia `200x200`: i simboli a sviluppo orizzontale (`OCULUS` `152x96`, `PEIRA` `154x98`, `CORIS` `140x114`) sono compensati rispetto ai simboli a sviluppo verticale/isometrico (`MNEME` `124x136`, `DEMON` `132x130`, `ANIMA` `136x120`).
  - Il marchio principale `HEXAD` (`138x156` nel simbolo; corpo tipografico `34pt`/`42pt` contro `28pt`/`36pt` dei motori) mantiene la gerarchia sovraordinata.

---

## 5. Dimensioni Minime e Regole d'Uso per Icone Piccole

| Variante | Dimensione minima consigliata | Note applicative |
| :--- | :--- | :--- |
| **Composizione verticale con nome** (`vertical_*`) | Altezza minima **`96 px`** (digitale) / **`22 mm`** (stampa) | Sotto i `96 px` di altezza usare il simbolo autonomo o la composizione orizzontale |
| **Composizione orizzontale con nome** (`horizontal_*`) | Altezza minima **`40 px`** (digitale) / **`10 mm`** (stampa) | Ideale per header, navbar e intestazioni documentali |
| **Simbolo autonomo standard** (`symbol_color`, `mono_*`) | **`48 x 48 px`** | Da `48 px` in su fino a grandi formati |
| **Variante semplificata per icone piccole** (`icon_small`) | **`24 x 24 px`** e **`32 x 32 px`** (fino a **`64 x 64 px`**) | Presenta tagli negativi ampliati (`+25%`) e contrasto netto per evitare la chiusura ottica delle fessure a `24 px` e `32 px` |

---

## 6. Struttura della Cartella `brand_identity_v1`

- `preview.html`: Pagina interattiva di anteprima comparativa su fondo scuro (`#101013`) e chiaro (`#F4F1EC`).
- `BRAND_GUIDELINES.md`: Presente guida con specifiche cromatiche, tipografiche, margini di rispetto e dimensioni minime.
- `fonts/`:
  - `Montserrat-Bold.ttf`: File font TrueType originale.
  - `OFL.txt` & `FONT_AND_LICENSE.md`: Licenza SIL Open Font License 1.1.
- `svg_distribution/<brand>/`: **84 file SVG vettoriali puri** (simboli e testi interamente convertiti in `<path>`, nessun tag `<text>`, nessun tag `<image>` raster):
  - `<brand>_symbol_color.svg` (Simbolo autonomo a colori)
  - `<brand>_horizontal_dark_bg.svg` & `<brand>_horizontal_light_bg.svg` (Composizione orizzontale con nome)
  - `<brand>_vertical_dark_bg.svg` & `<brand>_vertical_light_bg.svg` (Composizione verticale con nome)
  - `<brand>_mono_white.svg`, `<brand>_horizontal_mono_white.svg`, `<brand>_vertical_mono_white.svg` (Versioni monocromatiche bianche `#F4F1EC` con pieghe in spazio negativo)
  - `<brand>_mono_black.svg`, `<brand>_horizontal_mono_black.svg`, `<brand>_vertical_mono_black.svg` (Versioni monocromatiche nere `#101013` con pieghe in spazio negativo)
  - `<brand>_icon_small.svg` (Variante semplificata per icone piccole)
- `svg_editable_sources/<brand>/`: **56 file SVG sorgente modificabili** con elementi `<text>` editabili per tutte le composizioni orizzontali e verticali.
- `png_transparent/<brand>/`: **182 file PNG RGBA trasparenti** (inclusi `24px`, `32px`, `64px`, `256px`, `512px`, `1024px` per simboli e icone piccole, e `640x560` / `1120x360` per le composizioni verticali e orizzontali).
