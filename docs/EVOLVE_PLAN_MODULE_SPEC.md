# EVOLVE — Specyfikacja rozwoju modułu Plan

**Status:** zatwierdzony kierunek produktowy — do wdrożenia etapami  
**Zakres:** planowanie i zarządzanie planami treningu siłowego w obecnej fazie EVOLVE  
**Repozytorium:** `adamzamorski10-alt/EVOLVE-g`

Ten dokument opisuje docelowe zachowanie modułu Plan. Jest specyfikacją produktową, a nie założeniem, że wszystkie opisane funkcje już istnieją. Przed implementacją należy zweryfikować aktualny kod, przepływy danych i rzeczywisty stan aplikacji.

---

## 1. Cel modułu

Moduł Plan ma umożliwiać użytkownikowi:

1. skonfigurowanie swoich możliwości treningowych;
2. wygenerowanie wartościowego planu siłowego przez EVOLVE Smart;
3. przejrzenie i aktywowanie planu;
4. edytowanie aktywnego planu bez konieczności tworzenia go od początku;
5. zamianę ćwiczeń na sensowne alternatywy;
6. zapisywanie i ponowne wykorzystywanie planów;
7. zachowanie historii zmian i spójności z wykonywanymi sesjami oraz modułem Postępy.

Nie przebudowywać całej aplikacji od zera. Zachować działające elementy, istniejące dane i zgodność z pozostałymi modułami.

## 2. Zakres obecnej fazy

**Teraz rozwijamy kreator i zarządzanie planami siłowymi.**

Docelowo EVOLVE ma obsługiwać również planowanie treningów sportowych, w tym koszykówki. Nie należy jednak teraz rozwijać generatora sportowego ani mieszać go z bieżącym kreatorem siłowym.

- Ukryć lub usunąć z aktualnego interfejsu kreatora sekcję „Przygotowanie sportowe i cele dyscypliny”, wybór piłki nożnej, biegania i innych dyscyplin oraz sportowe opcje konfiguracji, które nie są obecnie używane.
- Nie usuwać pochopnie backendowych pól, danych, modeli ani fundamentów sportowych. Najpierw ustalić zależności i zachować kompatybilność.
- Koszykówka pozostaje osobnym, przyszłym obszarem rozwoju. Integrację jej sesji z harmonogramem i planowaniem zaprojektować w etapie Sport, a nie przez przedwczesne rozbudowywanie obecnego kreatora.
- Nie rozwijać teraz modułów Odżywianie i Regeneracja ani nie naruszać ich działających funkcji.

## 3. Docelowa struktura modułu Plan

Moduł ma mieć trzy logicznie rozdzielone obszary:

### A. Mój Plan — przegląd aktywnego planu

Zachować i dopracować obecny ekran, w miarę możliwości zachowując jego aktualny styl wizualny.

Powinien zawierać:

- nazwę aktywnego planu i oznaczenie planu inteligentnego EVOLVE;
- tygodniowy harmonogram z możliwością wyboru dnia;
- czytelne rozróżnienie treningu i odpoczynku;
- przycisk rozpoczęcia treningu dla wybranego dnia;
- listę ćwiczeń danego dnia;
- parametry ćwiczeń: serie, zakres powtórzeń, ciężar początkowy, przerwy i inne istotne wskazówki;
- dostęp do szczegółów ćwiczenia;
- akcje edycji, zamiany, dodawania, usuwania i zmiany kolejności ćwiczeń;
- sensowne podsumowanie realizacji tygodnia.

Analiza tygodnia ma rozróżniać co najmniej: brak zarejestrowanych danych, trening zaplanowany, trening wykonany i trening pominięty. Nie może sugerować zmniejszenia liczby dni tylko dlatego, że użytkownik nie ma jeszcze historii. Komunikaty muszą wynikać z rzeczywistych danych i uwzględniać daty oraz aktywny harmonogram.

### B. Kreator — EVOLVE Smart

Pozostawić jeden główny tryb tworzenia: **EVOLVE Smart**. Obecny tryb indywidualny/custom należy usunąć z widocznego UX kreatora, ponieważ na tym etapie nie jest częścią docelowego przepływu.

Nie oznacza to automatycznego usuwania kodu lub danych custom. Najpierw sprawdzić, czy są używane przez zapisane plany, starsze dane lub inne funkcje. Usuwać martwy kod dopiero wtedy, gdy jest to bezpieczne i uzasadnione.

#### Krok 1 — dostępność i czas

Użytkownik określa:

- dni tygodnia, w których może trenować;
- dostępne przedziały godzinowe, jeśli są obsługiwane;
- maksymalny lub preferowany czas treningu;
- lokalizację dla poszczególnych dni;
- sprzęt dostępny w danej lokalizacji.

Sprzęt musi być interpretowany spójnie przez kreator, generator, walidator i podgląd planu. Jeżeli poniedziałek odbywa się w domu, a środa na siłowni, ćwiczenia każdego dnia muszą być zgodne ze sprzętem dostępnej dla tego dnia lokalizacji. Nie ukrywać ostrzeżeń o niezgodności — naprawiać źródło rozbieżności.

Nie tworzyć kilku konkurencyjnych źródeł prawdy dla sprzętu. Ustalić i udokumentować jednoznaczną regułę rozstrzygania sprzętu globalnego, sprzętu lokalizacji, sprzętu dnia i presetów.

#### Krok 2 — cel i priorytety mięśniowe

Zachować interaktywną mapę ciała i priorytety 1–10 dla:

- klatki piersiowej;
- pleców;
- barków;
- bicepsów;
- tricepsów;
- brzucha;
- ud;
- pośladków;
- łydek.

Wyjaśnić użytkownikowi, że priorytet oznacza względny nacisk na daną partię, a nie automatyczne narzucenie maksymalnej objętości. Generator musi uwzględniać całkowitą objętość, nakładanie pracy pośredniej, regenerację, poziom zaawansowania, bezpieczeństwo i dostępny czas.

Zachować sensowne wartości domyślne i możliwość ich zmiany. Nie zmuszać użytkownika do konfigurowania zbędnych parametrów technicznych.

#### Krok 3 — generowanie planu

EVOLVE Smart dobiera odpowiednio do celu, profilu i ograniczeń:

- podział treningów w tygodniu;
- liczbę i dobór ćwiczeń;
- serie i zakresy powtórzeń;
- intensywność/RIR;
- ciężary początkowe, gdy możliwe jest ich wiarygodne oszacowanie;
- przerwy;
- progresję;
- przewidywany czas treningu.

Jakość planu jest ważniejsza niż samo spełnienie reguł generatora. Plan ma być praktyczny, spójny, bezpieczny i realistyczny. Nie przekraczać możliwości regeneracyjnych. Uwzględniać wiek użytkownika i bezpieczne zasady treningowe dla osób niepełnoletnich, jeśli dotyczy profilu.

#### Krok 4 — podgląd przed zapisem/aktywacją

Po wygenerowaniu pokazać pełny podgląd:

- tygodniowy rozkład treningów i odpoczynku;
- ćwiczenia każdego dnia;
- serie, powtórzenia, ciężary i przerwy;
- szacowany czas sesji;
- zgodność ze sprzętem i lokalizacją;
- podsumowanie rozkładu objętości mięśniowej;
- istotne ostrzeżenia i ograniczenia.

Użytkownik ma móc wrócić do ustawień i wygenerować kolejny wariant bez utraty danych formularza.

Dostępne akcje powinny być jasno rozdzielone: wygeneruj/podgląd, zapisz do biblioteki i aktywuj plan. Nie aktywować ani nie nadpisywać istniejącego planu bez wyraźnego działania użytkownika.

## 4. Edytor aktywnego planu

Przycisk „Edytuj” ma otwierać prawdziwy edytor istniejącego planu, a nie przekierowywać użytkownika do obecnego trybu custom ani udawać tworzenia planu od początku.

Edytor powinien udostępniać trzy poziomy zmian:

### A. Zmiana ustawień planu

Załadować aktualne ustawienia do formularza, umożliwić zmianę wybranych wartości:

- dni i dostępność;
- czas treningów;
- lokalizacje i sprzęt;
- priorytety mięśniowe;
- inne rzeczywiste ustawienia używane przez generator.

Po zmianie pokazać dwie jasne możliwości:

1. **Dostosuj obecny plan** — EVOLVE zachowuje możliwie dużo obecnej struktury i modyfikuje plan tylko w zakresie potrzebnym do spełnienia nowych ustawień. Nie może jednak zachowywać ćwiczeń, które stały się niezgodne ze sprzętem, czasem, ograniczeniami lub celem.
2. **Wygeneruj całkowicie nowy plan** — EVOLVE generuje nowy wariant od podstaw na podstawie zaktualizowanych ustawień.

W obu przypadkach użytkownik najpierw ogląda podgląd zmian i świadomie je zatwierdza. Nie nadpisywać aktywnego planu przed akceptacją.

### B. Zamiana ćwiczenia

Przy każdym ćwiczeniu dostępna jest akcja „Zamień”.

Po jej wybraniu pokazać kilka rzeczywistych, dostępnych alternatyw. Propozycje powinny być dobrane według:

- trenowanej partii i funkcji ćwiczenia;
- podobnego wzorca ruchowego i roli w planie;
- dostępnego sprzętu w danym dniu/lokalizacji;
- poziomu użytkownika i bezpieczeństwa;
- możliwości zachowania sensownej objętości i czasu sesji.

Przy każdej propozycji pokazać nazwę, krótki opis oraz istotne parametry. Użytkownik sam wybiera zamiennik. Nie ograniczać listy do losowych ćwiczeń tej samej szerokiej kategorii.

Po wyborze poprawnie zaktualizować plan, podgląd i zapis. Zmiana nie może modyfikować zakończonych sesji ani ich historycznych snapshotów.

### C. Edycja pojedynczego ćwiczenia

Umożliwić bezpieczną edycję odpowiednich parametrów, np.:

- liczby serii;
- zakresu powtórzeń lub czasu;
- przerw;
- ciężaru początkowego;
- kolejności ćwiczeń;
- dodania lub usunięcia ćwiczenia.

Walidować sensowność zmian i pokazywać ostrzeżenia, jeżeli wpływają na objętość, równowagę planu, czas, regenerację lub bezpieczeństwo. Użytkownik powinien rozumieć konsekwencje istotnych zmian.

## 5. Biblioteka planów

Zachować istniejącą bibliotekę/zapisane plany i dopracować ją jako osobny panel lub modal otwierany z zakładki Plan.

W obecnym zakresie wystarczy:

- przeglądanie zapisanych planów;
- podgląd szczegółów wybranego planu;
- zapisanie wygenerowanego planu do biblioteki;
- aktywowanie wybranego planu;
- bezpieczne usuwanie z potwierdzeniem.

W dalszym etapie można dodać:
- zmianę nazw planów;
- ulubione;
- filtrowanie i sortowanie;
- kategorie/etykiety;
- duplikowanie i łatwe tworzenie wariantu.

Nie traktować tych rozszerzeń jako blokujących ukończenie podstawowego kreatora i edytora. Nie duplikować niepotrzebnie całej logiki aktywnego planu.

## 6. Wersjonowanie i bezpieczeństwo danych

Wersjonowanie planów jest częścią docelowego rozwiązania, ale wdrażać je pragmatycznie, w zakresie potrzebnym do bezpiecznej edycji.

Wymagania:

- istotna zaakceptowana zmiana planu tworzy nową wersję lub równoważny, odtwarzalny zapis poprzedniego stanu;
- użytkownik może cofnąć ostatnią zmianę lub przywrócić poprzednią wersję, jeśli mechanizm jest już dostępny;
- przed zatwierdzeniem zmian istnieje podgląd;
- rozpoczęta sesja zachowuje snapshot planu z chwili rozpoczęcia;
- zakończone sesje, wyniki, historia i postępy nie zmieniają się wskutek późniejszej edycji planu;
- operacje edycji są spójne i odporne na przypadkowe wielokrotne wysłanie;
- zmiana planu nie może przypadkowo usuwać danych ani historii.

Nie budować rozbudowanego systemu audytowego dla samej infrastruktury. Wdrożyć najprostszy niezawodny model pasujący do aktualnej architektury.

## 7. Zachować i uporządkować istniejące funkcje

Ocenić i zachować, jeśli działają poprawnie:

- zapisywanie planu do biblioteki;
- aktywowanie planu;
- eksport planu do TXT;
- reset ustawień kreatora (z jasnym zakresem i potwierdzeniem, jeśli może usunąć wpisane dane);
- dodawanie ćwiczeń;
- Atlas Ćwiczeń;
- tygodniowy podgląd;
- szczegóły ćwiczeń;
- rozpoczęcie treningu z wybranego dnia.

Nie usuwać przycisków lub funkcji wyłącznie dlatego, że są trudne do dopracowania. Każda zmiana musi mieć określony cel i zachować spójność z modułami Trening, Historia i Postępy.

## 8. Kolejność wdrażania

AI programujące ma samodzielnie zweryfikować zależności i może skorygować kolejność, ale nie powinno rozdrabniać prac na sztuczne mikroetapy.

### Etap 1 — dopracowany kreator EVOLVE Smart

- prześledzić obecny przepływ tworzenia planu;
- usunąć z widocznego kreatora nieużywane tryby i sekcje sportowe;
- zachować mapę ciała i priorytety mięśniowe;
- uporządkować dostępność, lokalizacje i sprzęt;
- naprawić źródło niespójności walidacji sprzętu;
- dopracować podgląd, zapis i aktywację;
- zweryfikować jakość wygenerowanych planów na reprezentatywnych profilach.

### Etap 2 — właściwy edytor planu

- oddzielić edycję od tworzenia;
- ładować aktualne ustawienia;
- wdrożyć dostosowanie istniejącego planu oraz generowanie nowego wariantu;
- wdrożyć zamianę ćwiczeń z kilkoma trafnymi alternatywami;
- wdrożyć edycję, dodawanie, usuwanie i zmianę kolejności ćwiczeń;
- zabezpieczyć podgląd i zatwierdzanie zmian;
- zachować zgodność z aktywnymi i historycznymi sesjami.

### Etap 3 — biblioteka i wersjonowanie

- dopracować panel biblioteki i podstawowe operacje;
- zapewnić bezpieczną aktywację planu z biblioteki;
- wdrożyć pragmatyczne wersjonowanie/odtwarzanie;
- opcjonalnie dodać nazwy i ulubione, jeśli podstawowe przepływy są stabilne;
- dopracować eksport i analizę tygodnia.

Etapy można połączyć, jeśli kod i testy uzasadniają szybsze, bezpieczne wdrożenie. Nie zatrzymywać prac na samym audycie lub planowaniu.

## 9. Kryteria ukończenia modułu Plan

Moduł można uznać za dopracowany, gdy:

1. użytkownik może skonfigurować dni, czas, lokalizacje, sprzęt i priorytety mięśniowe;
2. EVOLVE Smart generuje realistyczny i spójny plan siłowy;
3. generator i walidator zgodnie interpretują sprzęt dla każdego dnia;
4. użytkownik widzi pełny podgląd przed zapisem i aktywacją;
5. można zapisać plan do biblioteki i aktywować go;
6. „Edytuj plan” otwiera edytor istniejącego planu, a nie kreator custom;
7. można zmienić ustawienia i wybrać dostosowanie planu albo wygenerowanie nowego;
8. można zamienić ćwiczenie, wybierając spośród kilku trafnych i dostępnych alternatyw;
9. można edytować podstawowe parametry, dodawać, usuwać i porządkować ćwiczenia;
10. historia wykonanych sesji i snapshoty pozostają niezmienione po edycji;
11. analiza tygodnia nie generuje mylących komunikatów przy braku danych;
12. działające funkcje Trening, Historia i Postępy nie ulegają regresji;
13. interfejs jest spójny, czytelny, responsywny i nie zawiera nieużywanych opcji;
14. najważniejsze przepływy są zweryfikowane testami i praktycznym E2E.

---

## 10. Zasady pracy implementacyjnej

- Najpierw zsynchronizować lokalny `main` z `origin/main` i sprawdzić stan roboczy.
- Repozytorium GitHub i lokalny katalog projektu są synchronizowane, ale nie zakładać, że lokalne zmiany są opublikowane.
- **Nie nadpisywać, nie usuwać, nie resetować ani nie commitować cudzych/niezacommitowanych zmian bez wyraźnej zgody.** Zachować je i uwzględnić przy synchronizacji.
- Nie używać destrukcyjnych migracji, `git reset --hard`, force push ani automatycznego czyszczenia plików.
- Przed zmianą architektury sprawdzić istniejące modele, API, frontend, dane i integrację z sesjami.
- Nie robić rewrite całego modułu, jeżeli można bezpiecznie poprawić istniejący kod.
- Nie uznawać istniejącej funkcji za działającą tylko dlatego, że istnieje przycisk lub endpoint.
- Testować rzeczywiste przepływy użytkownika, nie tylko pojedyncze funkcje.
- Aktualizować dokumentację i ten plan/roadmapę po zakończeniu istotnych etapów.
- Raportować krótko: co realnie zmieniono, co przetestowano, wynik, commit i następny priorytet.
- Samodzielnie podejmować decyzje techniczne. Pytać użytkownika tylko przy istotnych decyzjach produktowych, ryzyku utraty danych lub zmianie zatwierdzonego zakresu.

**Najważniejsze:** celem nie jest maksymalna liczba opcji, lecz profesjonalny, intuicyjny i niezawodny moduł, który tworzy dobre plany i pozwala wygodnie nimi zarządzać.
