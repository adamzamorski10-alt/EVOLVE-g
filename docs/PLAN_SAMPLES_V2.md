# Próbki planów treningowych - generator v2 (szablony sesji oparte na wzorcach ruchu)

Generowane realnym kodem z `PLAN_GENERATOR=v2` (`app.plan.deterministic.build_deterministic_plan` -> `build_split_plan`).
Serie są liczbami całkowitymi (pierwsze ćwiczenie złożone sesji dostaje górną wartość zakresu, pozostałe dolną).
estimated_minutes = Σ(serie × 1,25 min) + Σ(przerwa między seriami tego samego ćwiczenia × 1,0 min) + rozgrzewka 5 min + przejścia między ćwiczeniami (n−1) × 0,75 min + dodatkowy czas na ćwiczenia jednostronne (obie strony).

## persona 1 (3 dni, sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia)
- Split: `full_body_3` | Cel: masa mięśniowa | Poziom: początkujący | Sprzęt: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
- Dni treningowe: 3/3 | Niewypełnione: 0
- Diagnostyka: Objętość poniżej celu: Grupa barki boczne: 4 serii (główne 3 + pomocnicze 1), przydzielono 7 (brakuje 3). Grupa front_delts: 6 serii (główne 3 + pomocnicze 3), przydzielono 6 (brakuje 0). Grupa rear_delts: 3 serii (główne 2 + pomocnicze 1), przydzielono 5 (brakuje 2). Grupa czworogłowe: 6 serii (główne 6 + pomocnicze 0), przydzielono 9 (brakuje 3). Uwaga objętości: Grupa klatka: 11 serii (główne 11 + pomocnicze 0), powyżej przydziału 10, w suficie 12. Grupa plecy: 14 serii (główne 11 + pomocnicze 3), twardy sufit 13 (przekroczenie o 1). Grupa brzuch: 7 serii (główne 6 + pomocnicze 1), twardy sufit 7 (przekroczenie o 0). Grupa dwugłowe: 8 serii (główne 6 + pomocnicze 2), powyżej przydziału 8, w suficie 10. Grupa glutes: 7 serii (główne 3 + pomocnicze 4), powyżej przydziału 6, w suficie 10.

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 14 serii, Ciągnięcie = 13 serii (stosunek ciągnięcie/pchanie = 0.93)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | full_body_a | Przysiad goblet z hantlem | 3 | 6-12 | squat | - |
| Poniedziałek | full_body_a | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Poniedziałek | full_body_a | Wyciskanie sztangi leżąc | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | full_body_a | Wiosłowanie na maszynie siedząc (cable row) | 4 | 6-12 | horizontal_pull | - |
| Poniedziałek | full_body_a | Unoszenie hantli bokiem | 3 | 10-20 | isolation | - |
| Poniedziałek | full_body_a | Crunch na maszynie z linką | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 55 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Środa | full_body_b | Hip thrust z hantlem | 3 | 6-12 | hinge | - |
| Środa | full_body_b | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Środa | full_body_b | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | 6-12 | vertical_pull | - |
| Środa | full_body_b | Rozpiętki na bramie (kabel dolny) | 3 | 10-20 | isolation | - |
| Środa | full_body_b | Uginanie nóg leżąc | 3 | 10-20 | isolation | - |
| Środa | full_body_b | Odwodzenie hantli w opadzie | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 47 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Piątek | full_body_a | Leg press | 3 | 6-12 | squat | - |
| Piątek | full_body_a | Wznosy tułowia na ławce rzymskiej | 3 | 6-12 | hinge | - |
| Piątek | full_body_a | Wyciskanie hantli na skosie dodatnim | 4 | 6-12 | horizontal_push | - |
| Piątek | full_body_a | Wiosłowanie hantlami na ławce skosnej | 4 | 6-12 | horizontal_pull | - |
| Piątek | full_body_a | Pallof press na wyciągu | 3 | 10-20 | core | - |
| Piątek | full_body_a | Wspięcia na palce stojąc | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 52 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Przysiad goblet z hantlem | 3 | squat | nogi | żadne |
| Poniedziałek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Poniedziałek | Wyciskanie sztangi leżąc | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wiosłowanie na maszynie siedząc (cable row) | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Unoszenie hantli bokiem | 3 | isolation | barki | żadne |
| Poniedziałek | Crunch na maszynie z linką | 3 | core | brzuch | żadne |
| Środa | Hip thrust z hantlem | 3 | hinge | nogi | żadne |
| Środa | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Środa | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | vertical_pull | plecy | CIĄGNIĘCIE |
| Środa | Rozpiętki na bramie (kabel dolny) | 3 | isolation | klatka | PCHANIE |
| Środa | Uginanie nóg leżąc | 3 | isolation | nogi | żadne |
| Środa | Odwodzenie hantli w opadzie | 2 | isolation | barki | CIĄGNIĘCIE |
| Piątek | Leg press | 3 | squat | nogi | żadne |
| Piątek | Wznosy tułowia na ławce rzymskiej | 3 | hinge | plecy | CIĄGNIĘCIE |
| Piątek | Wyciskanie hantli na skosie dodatnim | 4 | horizontal_push | klatka | PCHANIE |
| Piątek | Wiosłowanie hantlami na ławce skosnej | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Piątek | Pallof press na wyciągu | 3 | core | brzuch | żadne |
| Piątek | Wspięcia na palce stojąc | 2 | isolation | nogi | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 14, Ciągnięcie: 16 (ratio: 1.14)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 3 | 11 |
| plecy | 3 | 14 |
| barki | 3 | 13 |
| biceps | 1 | 1 |
| triceps | 1 | 1 |
| nogi | 3 | 23 |
| brzuch | 2 | 7 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 11 | 7-10 |
| plecy (back) | 11 | 8-11 |
| barki boczne (side_delts) | 3 | 6-8 |
| biceps (biceps) | 0 | 4-7 |
| triceps (triceps) | 0 | 4-7 |
| czworogłowe (quads) | 6 | 7-10 |
| dwugłowe (hamstrings) | 6 | 6-8 |
| łydki (calves) | 2 | 4-7 |

## persona 2 (2 dni, hantle, ławka)
- Split: `full_body_2` | Cel: masa mięśniowa | Poziom: początkujący | Sprzęt: hantle, ławka
- Dni treningowe: 2/2 | Niewypełnione: 0
- Diagnostyka: Objętość poniżej celu: Grupa klatka: 8 serii (główne 8 + pomocnicze 0), przydzielono 10 (brakuje 2). Grupa plecy: 9 serii (główne 7 + pomocnicze 2), przydzielono 11 (brakuje 2). Grupa barki boczne: 4 serii (główne 3 + pomocnicze 1), przydzielono 7 (brakuje 3). Grupa front_delts: 4 serii (główne 3 + pomocnicze 1), przydzielono 6 (brakuje 2). Grupa rear_delts: 3 serii (główne 2 + pomocnicze 1), przydzielono 5 (brakuje 2). Grupa brzuch: 3 serii (główne 3 + pomocnicze 0), przydzielono 5 (brakuje 2). Grupa czworogłowe: 3 serii (główne 3 + pomocnicze 0), przydzielono 9 (brakuje 6). Grupa dwugłowe: 4 serii (główne 3 + pomocnicze 1), przydzielono 8 (brakuje 4). Grupa glutes: 5 serii (główne 3 + pomocnicze 2), przydzielono 6 (brakuje 1).

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 11 serii, Ciągnięcie = 9 serii (stosunek ciągnięcie/pchanie = 0.82)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | full_body_a | Przysiad goblet z hantlem | 3 | 6-12 | squat | - |
| Poniedziałek | full_body_a | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Poniedziałek | full_body_a | Wyciskanie hantli na skosie dodatnim | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | full_body_a | Wiosłowanie hantlami na ławce skosnej | 4 | 6-12 | horizontal_pull | - |
| Poniedziałek | full_body_a | Unoszenie hantli bokiem | 3 | 10-20 | isolation | - |
| Poniedziałek | full_body_a | Plank przedni | 3 | 45-60 s | core | - |
| | | **Szacowany czas sesji: 55 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Czwartek | full_body_b | Hip thrust z hantlem | 3 | 6-12 | hinge | - |
| Czwartek | full_body_b | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Czwartek | full_body_b | Wiosłowanie hantlem jednostronnie | 3 | 6-12 | horizontal_pull | - |
| Czwartek | full_body_b | Rozpiętki hantlami na podłodze | 4 | 10-20 | isolation | - |
| Czwartek | full_body_b | Wspięcia na palce stojąc | 2 | 10-20 | isolation | - |
| Czwartek | full_body_b | Odwodzenie hantli w opadzie | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 48 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Przysiad goblet z hantlem | 3 | squat | nogi | żadne |
| Poniedziałek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Poniedziałek | Wyciskanie hantli na skosie dodatnim | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wiosłowanie hantlami na ławce skosnej | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Unoszenie hantli bokiem | 3 | isolation | barki | żadne |
| Poniedziałek | Plank przedni | 3 | core | brzuch | żadne |
| Czwartek | Hip thrust z hantlem | 3 | hinge | nogi | żadne |
| Czwartek | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Czwartek | Wiosłowanie hantlem jednostronnie | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Czwartek | Rozpiętki hantlami na podłodze | 4 | isolation | klatka | PCHANIE |
| Czwartek | Wspięcia na palce stojąc | 2 | isolation | nogi | żadne |
| Czwartek | Odwodzenie hantli w opadzie | 2 | isolation | barki | CIĄGNIĘCIE |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 11, Ciągnięcie: 9 (ratio: 0.82)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 2 | 8 |
| plecy | 2 | 9 |
| barki | 2 | 12 |
| biceps | 1 | 1 |
| triceps | 0 | 0 |
| nogi | 2 | 14 |
| brzuch | 1 | 3 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 8 | 7-10 |
| plecy (back) | 7 | 8-11 |
| barki boczne (side_delts) | 3 | 6-8 |
| biceps (biceps) | 0 | 4-7 |
| triceps (triceps) | 0 | 4-7 |
| czworogłowe (quads) | 3 | 7-10 |
| dwugłowe (hamstrings) | 3 | 6-8 |
| łydki (calves) | 2 | 4-7 |

## persona 3 (4 dni, sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia)
- Split: `upper_lower_4` | Cel: masa mięśniowa | Poziom: średniozaawansowany | Sprzęt: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
- Dni treningowe: 4/4 | Niewypełnione: 0
- Diagnostyka: Objętość poniżej celu: Grupa klatka: 12 serii (główne 12 + pomocnicze 0), przydzielono 14 (brakuje 2). Grupa barki boczne: 9 serii (główne 8 + pomocnicze 1), przydzielono 10 (brakuje 1). Grupa front_delts: 6 serii (główne 3 + pomocnicze 3), przydzielono 9 (brakuje 3). Grupa rear_delts: 7 serii (główne 6 + pomocnicze 1), przydzielono 8 (brakuje 1). Grupa czworogłowe: 12 serii (główne 11 + pomocnicze 1), przydzielono 13 (brakuje 1). Grupa łydki: 7 serii (główne 7 + pomocnicze 0), przydzielono 9 (brakuje 2). Uwaga objętości: Grupa plecy: 19 serii (główne 13 + pomocnicze 6), powyżej przydziału 16, w suficie 20. Grupa biceps: 7 serii (główne 6 + pomocnicze 1), powyżej przydziału 6, w suficie 12. Grupa triceps: 8 serii (główne 5 + pomocnicze 3), powyżej przydziału 6, w suficie 12. Grupa brzuch: 7 serii (główne 6 + pomocnicze 1), powyżej przydziału 7, w suficie 10. Grupa glutes: 9 serii (główne 3 + pomocnicze 6), powyżej przydziału 8, w suficie 15.

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 20 serii, Ciągnięcie = 25 serii (stosunek ciągnięcie/pchanie = 1.25)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | upper_a | Wyciskanie sztangi leżąc | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | upper_a | Wiosłowanie na maszynie siedząc (cable row) | 3 | 6-12 | horizontal_pull | - |
| Poniedziałek | upper_a | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Poniedziałek | upper_a | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | 6-12 | vertical_pull | - |
| Poniedziałek | upper_a | Unoszenie hantli bokiem | 4 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Face pull na wyciągu (z liną) | 3 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Uginania na wyciągu | 3 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Prostowanie ramion na wyciągu | 3 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 70 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Wtorek | lower_a | Przysiad ze sztangą | 4 | 6-12 | squat | - |
| Wtorek | lower_a | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Wtorek | lower_a | Wykroki bułgarskie (na ławce) | 3 | 6-12 | lunge | - |
| Wtorek | lower_a | Uginanie nóg leżąc | 3 | 10-20 | isolation | - |
| Wtorek | lower_a | Wspięcia na palce stojąc | 4 | 10-20 | isolation | - |
| Wtorek | lower_a | Crunch na maszynie z linką | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 56 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Czwartek | upper_b | Wyciskanie sztangi na ławce skosnej | 4 | 6-12 | horizontal_push | - |
| Czwartek | upper_b | Wiosłowanie sztangą w opadzie tułowia | 4 | 6-12 | horizontal_pull | - |
| Czwartek | upper_b | Wiosłowanie hantlami na ławce skosnej | 3 | 6-12 | horizontal_pull | - |
| Czwartek | upper_b | Rozpiętki na bramie (kabel dolny) | 4 | 10-20 | isolation | - |
| Czwartek | upper_b | Unoszenie hantli bokiem | 4 | 10-20 | isolation | - |
| Czwartek | upper_b | Odwrotne rozpiętki na maszynie (rear delt fly) | 3 | 10-20 | isolation | - |
| Czwartek | upper_b | Uginania młotkowe | 3 | 10-20 | isolation | - |
| Czwartek | upper_b | French press ze sztangą stojąc | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 73 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Piątek | lower_b | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Piątek | lower_b | Leg press | 4 | 6-12 | squat | - |
| Piątek | lower_b | Wejścia na ławkę z hantlami | 3 | 6-12 | lunge | - |
| Piątek | lower_b | Uginanie nóg leżąc | 2 | 10-20 | isolation | - |
| Piątek | lower_b | Wspięcia na palce stojąc | 3 | 10-20 | isolation | - |
| Piątek | lower_b | Pallof press na wyciągu | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 51 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Wyciskanie sztangi leżąc | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wiosłowanie na maszynie siedząc (cable row) | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Poniedziałek | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | vertical_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Unoszenie hantli bokiem | 4 | isolation | barki | żadne |
| Poniedziałek | Face pull na wyciągu (z liną) | 3 | isolation | barki | CIĄGNIĘCIE |
| Poniedziałek | Uginania na wyciągu | 3 | isolation | biceps | CIĄGNIĘCIE |
| Poniedziałek | Prostowanie ramion na wyciągu | 3 | isolation | triceps | PCHANIE |
| Wtorek | Przysiad ze sztangą | 4 | squat | nogi | żadne |
| Wtorek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Wtorek | Wykroki bułgarskie (na ławce) | 3 | lunge | nogi | żadne |
| Wtorek | Uginanie nóg leżąc | 3 | isolation | nogi | żadne |
| Wtorek | Wspięcia na palce stojąc | 4 | isolation | nogi | żadne |
| Wtorek | Crunch na maszynie z linką | 3 | core | brzuch | żadne |
| Czwartek | Wyciskanie sztangi na ławce skosnej | 4 | horizontal_push | klatka | PCHANIE |
| Czwartek | Wiosłowanie sztangą w opadzie tułowia | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Czwartek | Wiosłowanie hantlami na ławce skosnej | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Czwartek | Rozpiętki na bramie (kabel dolny) | 4 | isolation | klatka | PCHANIE |
| Czwartek | Unoszenie hantli bokiem | 4 | isolation | barki | żadne |
| Czwartek | Odwrotne rozpiętki na maszynie (rear delt fly) | 3 | isolation | barki | CIĄGNIĘCIE |
| Czwartek | Uginania młotkowe | 3 | isolation | biceps | CIĄGNIĘCIE |
| Czwartek | French press ze sztangą stojąc | 2 | isolation | triceps | PCHANIE |
| Piątek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Piątek | Leg press | 4 | squat | nogi | żadne |
| Piątek | Wejścia na ławkę z hantlami | 3 | lunge | nogi | żadne |
| Piątek | Uginanie nóg leżąc | 2 | isolation | nogi | żadne |
| Piątek | Wspięcia na palce stojąc | 3 | isolation | nogi | żadne |
| Piątek | Pallof press na wyciągu | 3 | core | brzuch | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 20, Ciągnięcie: 25 (ratio: 1.25)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 2 | 12 |
| plecy | 2 | 19 |
| barki | 2 | 22 |
| biceps | 2 | 7 |
| triceps | 2 | 8 |
| nogi | 2 | 39 |
| brzuch | 2 | 7 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 12 | 10-14 |
| plecy (back) | 13 | 12-16 |
| barki boczne (side_delts) | 8 | 8-12 |
| biceps (biceps) | 6 | 6-10 |
| triceps (triceps) | 5 | 6-10 |
| czworogłowe (quads) | 11 | 10-14 |
| dwugłowe (hamstrings) | 11 | 8-12 |
| łydki (calves) | 7 | 6-10 |

## persona 7 pure bodyweight (3 dni, masa własna)
- Split: `full_body_3` | Cel: masa mięśniowa | Poziom: początkujący | Sprzęt: masa własna
- Dni treningowe: 3/3 | Niewypełnione: 0
- Diagnostyka: Brak ćwiczeń ciągnących bez drążka, stołu lub gum. Dodaj sprzęt w profilu, aby plan zawierał wiosłowanie i podciąganie. Uwaga: niektóre grupy poniżej celu objętości.

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 10 serii, Ciągnięcie = 3 serii (stosunek ciągnięcie/pchanie = 0.30)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | full_body_a | Przysiad z masą własną | 3 | 6-12 | squat | - |
| Poniedziałek | full_body_a | Mostek biodrowy | 3 | 6-12 | hinge | - |
| Poniedziałek | full_body_a | Pompki klasyczne | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | full_body_a | Prone Y-T-W raises | 2 | 10-20 | isolation | - |
| Poniedziałek | full_body_a | Plank przedni | 3 | 45-60 s | core | - |
| Poniedziałek | full_body_a | Wspięcia na palce stojąc | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 47 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Środa | full_body_b | Dobry poranek bez obciążenia | 3 | 6-12 | hinge | - |
| Środa | full_body_b | Pompki diamentowe na kolanach | 3 | 6-12 | horizontal_push | - |
| Środa | full_body_b | Wall sit | 2 | 30-45 s | squat | - |
| | | **Szacowany czas sesji: 24 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Piątek | full_body_a | Wykrok w tył | 3 | 6-12 | lunge | - |
| Piątek | full_body_a | Pompki wąskie | 3 | 6-12 | horizontal_push | - |
| Piątek | full_body_a | Reverse snow angel | 1 | 10-20 | isolation | - |
| Piątek | full_body_a | Dead bug | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 31 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Przysiad z masą własną | 3 | squat | nogi | żadne |
| Poniedziałek | Mostek biodrowy | 3 | hinge | nogi | żadne |
| Poniedziałek | Pompki klasyczne | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Prone Y-T-W raises | 2 | isolation | barki | CIĄGNIĘCIE |
| Poniedziałek | Plank przedni | 3 | core | brzuch | żadne |
| Poniedziałek | Wspięcia na palce stojąc | 2 | isolation | nogi | żadne |
| Środa | Dobry poranek bez obciążenia | 3 | hinge | plecy | CIĄGNIĘCIE |
| Środa | Pompki diamentowe na kolanach | 3 | horizontal_push | triceps | PCHANIE |
| Środa | Wall sit | 2 | squat | nogi | żadne |
| Piątek | Wykrok w tył | 3 | lunge | nogi | żadne |
| Piątek | Pompki wąskie | 3 | horizontal_push | triceps | PCHANIE |
| Piątek | Reverse snow angel | 1 | isolation | barki | CIĄGNIĘCIE |
| Piątek | Dead bug | 3 | core | brzuch | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 10, Ciągnięcie: 6 (ratio: 0.60)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 3 | 6 |
| plecy | 2 | 1 |
| barki | 2 | 5 |
| biceps | 0 | 0 |
| triceps | 3 | 7 |
| nogi | 3 | 17 |
| brzuch | 2 | 6 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 4 | 7-10 |
| plecy (back) | 0 | 8-11 |
| barki boczne (side_delts) | 0 | 6-8 |
| biceps (biceps) | 0 | 4-7 |
| triceps (triceps) | 6 | 4-7 |
| czworogłowe (quads) | 8 | 7-10 |
| dwugłowe (hamstrings) | 0 | 6-8 |
| łydki (calves) | 2 | 4-7 |

## intermediate gym 5d (5 dni, sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia)
- Split: `upper_lower_push_pull_legs_5` | Cel: masa mięśniowa | Poziom: średniozaawansowany | Sprzęt: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
- Dni treningowe: 5/5 | Niewypełnione: 0
- Diagnostyka: Objętość poniżej celu: Grupa klatka: 12 serii (główne 12 + pomocnicze 0), przydzielono 14 (brakuje 2). Grupa rear_delts: 6 serii (główne 6 + pomocnicze 0), przydzielono 8 (brakuje 2). Grupa dwugłowe: 10 serii (główne 9 + pomocnicze 1), przydzielono 11 (brakuje 1). Grupa glutes: 7 serii (główne 0 + pomocnicze 7), przydzielono 8 (brakuje 1). Grupa łydki: 7 serii (główne 7 + pomocnicze 0), przydzielono 9 (brakuje 2). Uwaga objętości: Grupa plecy: 18 serii (główne 12 + pomocnicze 6), powyżej przydziału 16, w suficie 20. Grupa barki boczne: 10 serii (główne 8 + pomocnicze 2), powyżej przydziału 10, w suficie 15. Grupa front_delts: 10 serii (główne 7 + pomocnicze 3), powyżej przydziału 9, w suficie 15. Grupa triceps: 10 serii (główne 6 + pomocnicze 4), powyżej przydziału 6, w suficie 12. Grupa brzuch: 7 serii (główne 6 + pomocnicze 1), powyżej przydziału 7, w suficie 10. Grupa czworogłowe: 16 serii (główne 16 + pomocnicze 0), powyżej przydziału 13, w suficie 17.

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 25 serii, Ciągnięcie = 24 serii (stosunek ciągnięcie/pchanie = 0.96)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | upper_a | Wyciskanie sztangi leżąc | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | upper_a | Wiosłowanie na maszynie siedząc (cable row) | 3 | 6-12 | horizontal_pull | - |
| Poniedziałek | upper_a | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Poniedziałek | upper_a | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | 6-12 | vertical_pull | - |
| Poniedziałek | upper_a | Unoszenie hantli bokiem | 4 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Face pull na wyciągu (z liną) | 3 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Uginania na wyciągu | 2 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Prostowanie ramion na wyciągu | 3 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 67 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Wtorek | lower_a | Przysiad ze sztangą | 4 | 6-12 | squat | - |
| Wtorek | lower_a | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Wtorek | lower_a | Wykroki bułgarskie (na ławce) | 3 | 6-12 | lunge | - |
| Wtorek | lower_a | Uginanie nóg leżąc | 3 | 10-20 | isolation | - |
| Wtorek | lower_a | Wspięcia na palce stojąc | 4 | 10-20 | isolation | - |
| Wtorek | lower_a | Crunch na maszynie z linką | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 56 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Środa | push | Wyciskanie sztangi na ławce skosnej | 4 | 6-12 | horizontal_push | - |
| Środa | push | Wyciskanie żołnierskie (military press) ze sztangą | 4 | 6-12 | vertical_push | - |
| Środa | push | Rozpiętki na bramie (kabel dolny) | 4 | 10-20 | isolation | - |
| Środa | push | Unoszenie hantli bokiem | 4 | 10-20 | isolation | - |
| Środa | push | Francuskie wyciskanie hantli oburącz zza głowy | 3 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 53 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Piątek | pull | Wiosłowanie sztangą w opadzie tułowia | 4 | 6-12 | horizontal_pull | - |
| Piątek | pull | Face pull na wyciągu (z liną) | 3 | 10-20 | isolation | - |
| Piątek | pull | Uginania ze sztangą stojąc | 2 | 10-20 | isolation | - |
| Piątek | pull | Uginania młotkowe | 2 | 10-20 | isolation | - |
| Piątek | pull | Szrugsy ze sztangą | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 37 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Sobota | legs | Leg press | 4 | 6-12 | squat | - |
| Sobota | legs | Rumuński martwy ciąg ze sztangą | 3 | 6-12 | hinge | - |
| Sobota | legs | Wykroki w marszu z hantlami | 3 | 6-12 | lunge | - |
| Sobota | legs | Wyprosty nóg na maszynie | 2 | 10-20 | isolation | - |
| Sobota | legs | Wspięcia na palce stojąc | 3 | 10-20 | isolation | - |
| Sobota | legs | Pallof press na wyciągu | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 51 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Wyciskanie sztangi leżąc | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wiosłowanie na maszynie siedząc (cable row) | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Poniedziałek | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | vertical_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Unoszenie hantli bokiem | 4 | isolation | barki | żadne |
| Poniedziałek | Face pull na wyciągu (z liną) | 3 | isolation | barki | CIĄGNIĘCIE |
| Poniedziałek | Uginania na wyciągu | 2 | isolation | biceps | CIĄGNIĘCIE |
| Poniedziałek | Prostowanie ramion na wyciągu | 3 | isolation | triceps | PCHANIE |
| Wtorek | Przysiad ze sztangą | 4 | squat | nogi | żadne |
| Wtorek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Wtorek | Wykroki bułgarskie (na ławce) | 3 | lunge | nogi | żadne |
| Wtorek | Uginanie nóg leżąc | 3 | isolation | nogi | żadne |
| Wtorek | Wspięcia na palce stojąc | 4 | isolation | nogi | żadne |
| Wtorek | Crunch na maszynie z linką | 3 | core | brzuch | żadne |
| Środa | Wyciskanie sztangi na ławce skosnej | 4 | horizontal_push | klatka | PCHANIE |
| Środa | Wyciskanie żołnierskie (military press) ze sztangą | 4 | vertical_push | barki | PCHANIE |
| Środa | Rozpiętki na bramie (kabel dolny) | 4 | isolation | klatka | PCHANIE |
| Środa | Unoszenie hantli bokiem | 4 | isolation | barki | żadne |
| Środa | Francuskie wyciskanie hantli oburącz zza głowy | 3 | isolation | triceps | PCHANIE |
| Piątek | Wiosłowanie sztangą w opadzie tułowia | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Piątek | Face pull na wyciągu (z liną) | 3 | isolation | barki | CIĄGNIĘCIE |
| Piątek | Uginania ze sztangą stojąc | 2 | isolation | biceps | CIĄGNIĘCIE |
| Piątek | Uginania młotkowe | 2 | isolation | biceps | CIĄGNIĘCIE |
| Piątek | Szrugsy ze sztangą | 2 | isolation | plecy | CIĄGNIĘCIE |
| Sobota | Leg press | 4 | squat | nogi | żadne |
| Sobota | Rumuński martwy ciąg ze sztangą | 3 | hinge | nogi | żadne |
| Sobota | Wykroki w marszu z hantlami | 3 | lunge | nogi | żadne |
| Sobota | Wyprosty nóg na maszynie | 2 | isolation | nogi | żadne |
| Sobota | Wspięcia na palce stojąc | 3 | isolation | nogi | żadne |
| Sobota | Pallof press na wyciągu | 3 | core | brzuch | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 25, Ciągnięcie: 24 (ratio: 0.96)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 2 | 12 |
| plecy | 2 | 18 |
| barki | 3 | 26 |
| biceps | 2 | 6 |
| triceps | 2 | 10 |
| nogi | 2 | 40 |
| brzuch | 2 | 7 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 12 | 10-14 |
| plecy (back) | 12 | 12-16 |
| barki boczne (side_delts) | 8 | 8-12 |
| biceps (biceps) | 6 | 6-10 |
| triceps (triceps) | 6 | 6-10 |
| czworogłowe (quads) | 16 | 10-14 |
| dwugłowe (hamstrings) | 9 | 8-12 |
| łydki (calves) | 7 | 6-10 |

## intermediate gym 6d (6 dni, sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia)
- Split: `push_pull_legs_x2_6` | Cel: masa mięśniowa | Poziom: średniozaawansowany | Sprzęt: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
- Dni treningowe: 6/6 | Niewypełnione: 0
- Diagnostyka: Objętość poniżej celu: Grupa rear_delts: 6 serii (główne 6 + pomocnicze 0), przydzielono 8 (brakuje 2). Grupa dwugłowe: 10 serii (główne 9 + pomocnicze 1), przydzielono 11 (brakuje 1). Grupa glutes: 8 serii (główne 3 + pomocnicze 5), przydzielono 8 (brakuje 0). Grupa łydki: 7 serii (główne 7 + pomocnicze 0), przydzielono 9 (brakuje 2). Uwaga objętości: Grupa plecy: 18 serii (główne 12 + pomocnicze 6), powyżej przydziału 16, w suficie 20. Grupa barki boczne: 10 serii (główne 8 + pomocnicze 2), powyżej przydziału 10, w suficie 15. Grupa front_delts: 10 serii (główne 7 + pomocnicze 3), powyżej przydziału 9, w suficie 15. Grupa biceps: 9 serii (główne 9 + pomocnicze 0), powyżej przydziału 6, w suficie 12. Grupa triceps: 10 serii (główne 6 + pomocnicze 4), powyżej przydziału 6, w suficie 12. Grupa brzuch: 8 serii (główne 6 + pomocnicze 2), powyżej przydziału 7, w suficie 10. Grupa czworogłowe: 14 serii (główne 13 + pomocnicze 1), powyżej przydziału 13, w suficie 17.

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 27 serii, Ciągnięcie = 27 serii (stosunek ciągnięcie/pchanie = 1.00)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | push | Wyciskanie sztangi leżąc | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | push | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Poniedziałek | push | Rozpiętki na bramie (kabel dolny) | 3 | 10-20 | isolation | - |
| Poniedziałek | push | Unoszenie hantli bokiem | 4 | 10-20 | isolation | - |
| Poniedziałek | push | Prostowanie ramion na wyciągu | 3 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 48 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Wtorek | pull | Wiosłowanie na maszynie siedząc (cable row) | 3 | 6-12 | horizontal_pull | - |
| Wtorek | pull | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | 6-12 | vertical_pull | - |
| Wtorek | pull | Face pull na wyciągu (z liną) | 3 | 10-20 | isolation | - |
| Wtorek | pull | Uginania na wyciągu | 3 | 10-20 | isolation | - |
| Wtorek | pull | Uginania młotkowe | 2 | 10-20 | isolation | - |
| Wtorek | pull | Szrugsy ze sztangą | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 44 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Środa | legs | Leg press | 4 | 6-12 | squat | - |
| Środa | legs | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Środa | legs | Wykroki w marszu z hantlami | 3 | 6-12 | lunge | - |
| Środa | legs | Uginanie nóg leżąc | 3 | 10-20 | isolation | - |
| Środa | legs | Wspięcia na palce stojąc | 4 | 10-20 | isolation | - |
| Środa | legs | Crunch na maszynie z linką | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 56 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Czwartek | push | Wyciskanie sztangi na ławce skosnej | 4 | 6-12 | horizontal_push | - |
| Czwartek | push | Wyciskanie żołnierskie (military press) ze sztangą | 4 | 6-12 | vertical_push | - |
| Czwartek | push | Rozpiętki na maszynie (pec deck) | 3 | 10-20 | isolation | - |
| Czwartek | push | Unoszenie hantli bokiem | 4 | 10-20 | isolation | - |
| Czwartek | push | Francuskie wyciskanie hantli oburącz zza głowy | 3 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 50 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Piątek | pull | Wiosłowanie sztangą w opadzie tułowia | 4 | 6-12 | horizontal_pull | - |
| Piątek | pull | Face pull na wyciągu (z liną) | 3 | 10-20 | isolation | - |
| Piątek | pull | Uginania ze sztangą stojąc | 2 | 10-20 | isolation | - |
| Piątek | pull | Uginania hantlami naprzemiennie | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 33 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Sobota | legs | Front squat | 4 | 6-12 | squat | - |
| Sobota | legs | Rumuński martwy ciąg ze sztangą | 3 | 6-12 | hinge | - |
| Sobota | legs | Wejścia na ławkę z hantlami | 3 | 6-12 | lunge | - |
| Sobota | legs | Wyprosty nóg na maszynie | 2 | 10-20 | isolation | - |
| Sobota | legs | Wspięcia na palce stojąc | 3 | 10-20 | isolation | - |
| Sobota | legs | Pallof press na wyciągu | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 51 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Wyciskanie sztangi leżąc | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Poniedziałek | Rozpiętki na bramie (kabel dolny) | 3 | isolation | klatka | PCHANIE |
| Poniedziałek | Unoszenie hantli bokiem | 4 | isolation | barki | żadne |
| Poniedziałek | Prostowanie ramion na wyciągu | 3 | isolation | triceps | PCHANIE |
| Wtorek | Wiosłowanie na maszynie siedząc (cable row) | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Wtorek | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | vertical_pull | plecy | CIĄGNIĘCIE |
| Wtorek | Face pull na wyciągu (z liną) | 3 | isolation | barki | CIĄGNIĘCIE |
| Wtorek | Uginania na wyciągu | 3 | isolation | biceps | CIĄGNIĘCIE |
| Wtorek | Uginania młotkowe | 2 | isolation | biceps | CIĄGNIĘCIE |
| Wtorek | Szrugsy ze sztangą | 2 | isolation | plecy | CIĄGNIĘCIE |
| Środa | Leg press | 4 | squat | nogi | żadne |
| Środa | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Środa | Wykroki w marszu z hantlami | 3 | lunge | nogi | żadne |
| Środa | Uginanie nóg leżąc | 3 | isolation | nogi | żadne |
| Środa | Wspięcia na palce stojąc | 4 | isolation | nogi | żadne |
| Środa | Crunch na maszynie z linką | 3 | core | brzuch | żadne |
| Czwartek | Wyciskanie sztangi na ławce skosnej | 4 | horizontal_push | klatka | PCHANIE |
| Czwartek | Wyciskanie żołnierskie (military press) ze sztangą | 4 | vertical_push | barki | PCHANIE |
| Czwartek | Rozpiętki na maszynie (pec deck) | 3 | isolation | klatka | PCHANIE |
| Czwartek | Unoszenie hantli bokiem | 4 | isolation | barki | żadne |
| Czwartek | Francuskie wyciskanie hantli oburącz zza głowy | 3 | isolation | triceps | PCHANIE |
| Piątek | Wiosłowanie sztangą w opadzie tułowia | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Piątek | Face pull na wyciągu (z liną) | 3 | isolation | barki | CIĄGNIĘCIE |
| Piątek | Uginania ze sztangą stojąc | 2 | isolation | biceps | CIĄGNIĘCIE |
| Piątek | Uginania hantlami naprzemiennie | 2 | isolation | biceps | CIĄGNIĘCIE |
| Sobota | Front squat | 4 | squat | nogi | żadne |
| Sobota | Rumuński martwy ciąg ze sztangą | 3 | hinge | nogi | żadne |
| Sobota | Wejścia na ławkę z hantlami | 3 | lunge | nogi | żadne |
| Sobota | Wyprosty nóg na maszynie | 2 | isolation | nogi | żadne |
| Sobota | Wspięcia na palce stojąc | 3 | isolation | nogi | żadne |
| Sobota | Pallof press na wyciągu | 3 | core | brzuch | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 27, Ciągnięcie: 27 (ratio: 1.00)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 2 | 14 |
| plecy | 2 | 18 |
| barki | 4 | 26 |
| biceps | 2 | 9 |
| triceps | 2 | 10 |
| nogi | 2 | 39 |
| brzuch | 2 | 8 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 14 | 10-14 |
| plecy (back) | 12 | 12-16 |
| barki boczne (side_delts) | 8 | 8-12 |
| biceps (biceps) | 9 | 6-10 |
| triceps (triceps) | 6 | 6-10 |
| czworogłowe (quads) | 13 | 10-14 |
| dwugłowe (hamstrings) | 9 | 8-12 |
| łydki (calves) | 7 | 6-10 |

## intermediate gym 1d (1 dni, sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia)
- Split: `full_body_1` | Cel: masa mięśniowa | Poziom: średniozaawansowany | Sprzęt: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
- Dni treningowe: 1/1 | Niewypełnione: 0
- Diagnostyka: Uwaga: niektóre grupy poniżej celu objętości.

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 7 serii, Ciągnięcie = 8 serii (stosunek ciągnięcie/pchanie = 1.14)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | full_body_1_ext | Przysiad ze sztangą | 4 | 6-12 | squat | - |
| Poniedziałek | full_body_1_ext | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Poniedziałek | full_body_1_ext | Wyciskanie sztangi leżąc | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | full_body_1_ext | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Poniedziałek | full_body_1_ext | Wiosłowanie na maszynie siedząc (cable row) | 4 | 6-12 | horizontal_pull | - |
| Poniedziałek | full_body_1_ext | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 4 | 6-12 | vertical_pull | - |
| Poniedziałek | full_body_1_ext | Wspięcia na palce stojąc | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 65 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Przysiad ze sztangą | 4 | squat | nogi | żadne |
| Poniedziałek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Poniedziałek | Wyciskanie sztangi leżąc | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Poniedziałek | Wiosłowanie na maszynie siedząc (cable row) | 4 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 4 | vertical_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Wspięcia na palce stojąc | 2 | isolation | nogi | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 7, Ciągnięcie: 8 (ratio: 1.14)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 1 | 4 |
| plecy | 1 | 11 |
| barki | 1 | 5 |
| biceps | 0 | 0 |
| triceps | 1 | 1 |
| nogi | 1 | 11 |
| brzuch | 0 | 0 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 4 | 10-14 |
| plecy (back) | 8 | 12-16 |
| barki boczne (side_delts) | 0 | 8-12 |
| biceps (biceps) | 0 | 6-10 |
| triceps (triceps) | 0 | 6-10 |
| czworogłowe (quads) | 4 | 10-14 |
| dwugłowe (hamstrings) | 3 | 8-12 |
| łydki (calves) | 2 | 6-10 |

## beginner gym 4d (4 dni, sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia)
- Split: `upper_lower_4` | Cel: masa mięśniowa | Poziom: początkujący | Sprzęt: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
- Dni treningowe: 4/4 | Niewypełnione: 0
- Diagnostyka: Objętość poniżej celu: Grupa klatka: 8 serii (główne 8 + pomocnicze 0), przydzielono 10 (brakuje 2). Grupa barki boczne: 4 serii (główne 3 + pomocnicze 1), przydzielono 7 (brakuje 3). Grupa front_delts: 6 serii (główne 3 + pomocnicze 3), przydzielono 6 (brakuje 0). Grupa rear_delts: 3 serii (główne 2 + pomocnicze 1), przydzielono 5 (brakuje 2). Uwaga objętości: Grupa plecy: 12 serii (główne 9 + pomocnicze 3), powyżej przydziału 11, w suficie 13. Grupa brzuch: 7 serii (główne 6 + pomocnicze 1), twardy sufit 7 (przekroczenie o 0). Grupa czworogłowe: 10 serii (główne 8 + pomocnicze 2), powyżej przydziału 9, w suficie 12. Grupa glutes: 10 serii (główne 6 + pomocnicze 4), twardy sufit 10 (przekroczenie o 0).

- Balans pchanie/ciągnięcie (metoda R16, obliczona z planu dni przez calculate_push_pull_sets): Pchanie = 15 serii, Ciągnięcie = 15 serii (stosunek ciągnięcie/pchanie = 1.00)

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Poniedziałek | upper_a | Wyciskanie sztangi leżąc | 4 | 6-12 | horizontal_push | - |
| Poniedziałek | upper_a | Wiosłowanie na maszynie siedząc (cable row) | 3 | 6-12 | horizontal_pull | - |
| Poniedziałek | upper_a | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | 6-12 | vertical_pull | - |
| Poniedziałek | upper_a | Unoszenie hantli bokiem | 3 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Uginania na wyciągu | 2 | 10-20 | isolation | - |
| Poniedziałek | upper_a | Prostowanie ramion na wyciągu | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 47 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Wtorek | lower_a | Przysiad goblet z hantlem | 3 | 6-12 | squat | - |
| Wtorek | lower_a | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Wtorek | lower_a | Wejścia na ławkę z hantlami | 3 | 6-12 | lunge | - |
| Wtorek | lower_a | Uginanie nóg leżąc | 2 | 10-20 | isolation | - |
| Wtorek | lower_a | Wspięcia na palce stojąc | 2 | 10-20 | isolation | - |
| Wtorek | lower_a | Crunch na maszynie z linką | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 45 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Czwartek | upper_b | Wyciskanie hantli na skosie dodatnim | 4 | 6-12 | horizontal_push | - |
| Czwartek | upper_b | Wyciskanie hantli nad głowę siedząc | 3 | 6-12 | vertical_push | - |
| Czwartek | upper_b | Wiosłowanie hantlami na ławce skosnej | 3 | 6-12 | horizontal_pull | - |
| Czwartek | upper_b | Face pull na wyciągu (z liną) | 2 | 10-20 | isolation | - |
| Czwartek | upper_b | Uginania młotkowe | 2 | 10-20 | isolation | - |
| Czwartek | upper_b | Triceps kick-back hantlem | 2 | 10-20 | isolation | - |
| | | **Szacowany czas sesji: 45 min** | | | | |

| Dzień | Sesja | ćwiczenie | serie | powtórzenia | wzorzec ruchu | diagnostics |
|-------|-------|-------------|-------|-------------|---------------|-------------|
| Piątek | lower_b | Rumuński martwy ciąg z hantlami | 3 | 6-12 | hinge | - |
| Piątek | lower_b | Leg press | 3 | 6-12 | squat | - |
| Piątek | lower_b | Wejścia na ławkę z hantlami | 3 | 6-12 | lunge | - |
| Piątek | lower_b | Wyprosty nóg na maszynie | 2 | 10-20 | isolation | - |
| Piątek | lower_b | Wspięcia na palce stojąc | 2 | 10-20 | isolation | - |
| Piątek | lower_b | Pallof press na wyciągu | 3 | 10-20 | core | - |
| | | **Szacowany czas sesji: 45 min** | | | | |

### Klasyfikacja ćwiczeń (pchanie / ciągnięcie / żadne — osobna metoda klasyfikacji)
| Dzień | ćwiczenie | Serie | Wzorzec ruchu | Grupa główna | Klasyfikacja |
|-------|-----------|-------|---------------|--------------|--------------|
| Poniedziałek | Wyciskanie sztangi leżąc | 4 | horizontal_push | klatka | PCHANIE |
| Poniedziałek | Wiosłowanie na maszynie siedząc (cable row) | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Ściąganie drążka wyciągu do klatki (szeroki chwyt) | 3 | vertical_pull | plecy | CIĄGNIĘCIE |
| Poniedziałek | Unoszenie hantli bokiem | 3 | isolation | barki | żadne |
| Poniedziałek | Uginania na wyciągu | 2 | isolation | biceps | CIĄGNIĘCIE |
| Poniedziałek | Prostowanie ramion na wyciągu | 2 | isolation | triceps | PCHANIE |
| Wtorek | Przysiad goblet z hantlem | 3 | squat | nogi | żadne |
| Wtorek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Wtorek | Wejścia na ławkę z hantlami | 3 | lunge | nogi | żadne |
| Wtorek | Uginanie nóg leżąc | 2 | isolation | nogi | żadne |
| Wtorek | Wspięcia na palce stojąc | 2 | isolation | nogi | żadne |
| Wtorek | Crunch na maszynie z linką | 3 | core | brzuch | żadne |
| Czwartek | Wyciskanie hantli na skosie dodatnim | 4 | horizontal_push | klatka | PCHANIE |
| Czwartek | Wyciskanie hantli nad głowę siedząc | 3 | vertical_push | barki | PCHANIE |
| Czwartek | Wiosłowanie hantlami na ławce skosnej | 3 | horizontal_pull | plecy | CIĄGNIĘCIE |
| Czwartek | Face pull na wyciągu (z liną) | 2 | isolation | barki | CIĄGNIĘCIE |
| Czwartek | Uginania młotkowe | 2 | isolation | biceps | CIĄGNIĘCIE |
| Czwartek | Triceps kick-back hantlem | 2 | isolation | triceps | PCHANIE |
| Piątek | Rumuński martwy ciąg z hantlami | 3 | hinge | nogi | żadne |
| Piątek | Leg press | 3 | squat | nogi | żadne |
| Piątek | Wejścia na ławkę z hantlami | 3 | lunge | nogi | żadne |
| Piątek | Wyprosty nóg na maszynie | 2 | isolation | nogi | żadne |
| Piątek | Wspięcia na palce stojąc | 2 | isolation | nogi | żadne |
| Piątek | Pallof press na wyciągu | 3 | core | brzuch | żadne |
| **SUMA (klasyfikacja per ćwiczenie)** | | | | | **Pchanie: 15, Ciągnięcie: 15 (ratio: 1.00)** |

### weekly_summary

#### Serie i sesje na grupę mięśniową
| Grupa mięśniowa | Sesje w tygodniu | Serie robocze w tygodniu |
|-----------------|------------------|--------------------------|
| klatka | 2 | 8 |
| plecy | 2 | 12 |
| barki | 2 | 13 |
| biceps | 2 | 5 |
| triceps | 2 | 5 |
| nogi | 2 | 32 |
| brzuch | 2 | 7 |

#### Serie na mięsień (podgrupy)
| Mięsień (podgrupa) | Serie robocze w tygodniu | Cel serii (min-max) |
|--------------------|--------------------------|---------------------|
| klatka (chest) | 8 | 7-10 |
| plecy (back) | 9 | 8-11 |
| barki boczne (side_delts) | 3 | 6-8 |
| biceps (biceps) | 4 | 4-7 |
| triceps (triceps) | 4 | 4-7 |
| czworogłowe (quads) | 8 | 7-10 |
| dwugłowe (hamstrings) | 8 | 6-8 |
| łydki (calves) | 4 | 4-7 |

