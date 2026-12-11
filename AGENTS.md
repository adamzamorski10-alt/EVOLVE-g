# Instrukcje dla agentów pracujących nad EVOLVE

## Obowiązkowy kontekst przed zadaniem

1. Przeczytaj [indeks dokumentacji](docs/README.md).
2. Przeczytaj [aktualny raport stanu repozytorium i handoff](docs/EVOLVE_CURRENT_STATE.md).
3. Przeczytaj odpowiedni dokument domenowy, np. `docs/STRENGTH_TRAINING_SYSTEM_DIRECTION.md`.
4. Sprawdź bieżący branch, SHA i stan plików. Historyczne raporty Stage mogą zawierać statusy, które już się zmieniły.

## Zasady pracy

- Zawsze pisz czytelne, krótkie i konkretne podsumowanie zmian na końcu.
- Pisz kod profesjonalnie, prosto i zgodnie z najlepszymi praktykami.
- Szukaj najlepszego rozwiązania, ale wybieraj najmniejszą zmianę, która naprawia potwierdzony problem.
- Preferuj poprawki u źródła zamiast powierzchownych obejść.
- Nie przepisuj całych modułów ani nie twórz infrastruktury bez wykazanej potrzeby.
- Nie zakładaj działania kodu bez testu, uruchomienia lub innego dowodu.
- Gdy zmieniasz zachowanie programu, sprawdzaj skutki uboczne i kompatybilność.
- Rozróżniaj potwierdzony błąd, ryzyko, hipotezę, ograniczenie i brak danych.
- Nie oznaczaj funkcji jako gotowej tylko dlatego, że istnieją model, endpoint lub widok.
- Sprawdzaj przepływ: **STORED → READ → USED → CHANGES BEHAVIOR → TESTED**.
- Zachowuj user scoping, ownership, planned-vs-actual, provenance i deterministyczne reguły.
- Bezpieczeństwo i ograniczenia użytkownika mają pierwszeństwo przed optymalizacją.
- AI/LLM nie może zastępować deterministycznego rdzenia planowania i adaptacji.

## EVOLVE — priorytet produktowy

Najważniejsze są:
1. jakość generowania planów;
2. bezpieczne i praktyczne wykonanie treningu;
3. progresja oparta na rzeczywistych wynikach;
4. adaptacja ćwiczeń i całego planu;
5. spójne wykorzystanie recovery, sportu, celów i historii.

AI Manager, autonomiczni agenci, dodatkowe platformy benchmarkowe, nowe dashboardy i duże refaktory są odroczone, jeśli nie rozwiązują konkretnego problemu core loop.

## Testy i raportowanie

- Uruchom najpierw testy celowane dla zmienionego obszaru.
- Dla zmian w planowaniu/adaptacji sprawdź również odpowiednie testy integracyjne.
- Sprawdź zgodność migracji, jeśli zmieniasz modele lub bazę.
- Nie twierdź, że pełny CI przechodzi, jeśli uruchomiono tylko część testów.
- W raporcie podaj dokładne polecenia, wyniki, pliki i pozostałe ryzyka.

## Git i bezpieczeństwo zmian

- Nie wykonuj destrukcyjnych operacji Git bez wyraźnego polecenia.
- Nie używaj `reset --hard`, `clean`, force-push ani automatycznego usuwania niezacommitowanych plików.
- Nie dołączaj cudzych zmian do commita.
- Nie publikuj sekretów, tokenów, pełnych connection stringów ani danych prywatnych.
- Nie zmieniaj produkcyjnej bazy ani realnych kont w ramach testów.

## Odpowiedź końcowa

Najpierw podaj efekt, następnie weryfikację, a na końcu ograniczenia i następny konkretny krok. Jeśli czegoś nie sprawdzono, napisz to wprost.
