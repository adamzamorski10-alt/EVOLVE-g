# EVOLVE — adaptacyjny plan koszykarski: decyzje produktowe

**Data:** 2027-01-01  
**Status:** zaakceptowany kierunek produktu; opisuje wymagania docelowe, nie deklaruje istniejącej implementacji.  
**Zakres:** `Plan → Plan sportowy`, `Sport → Plan rozwoju`, generator koszykarski, drille i cotygodniowa adaptacja.

Powiązane dokumenty: `EVOLVE_PRODUCT_VISION.md`, `EVOLVE_SPORT_MODULE_SPEC.md`, `EVOLVE_SPORT_PRODUCT_DECISIONS_2026-12-26.md`.

> Przed implementacją zsynchronizować repo z najnowszym `origin/main`, sprawdzić branch, SHA i working tree. Zweryfikować istniejące modele, API, katalog drillów i przepływy. Nie zakładać, że funkcje opisane tutaj już istnieją. Rozwijać obecny system, bez duplikowania generatora, katalogu, loggera ani źródeł prawdy.

## 1. Rozdział odpowiedzialności ekranów

### Plan → Plan sportowy
Centrum konfiguracji, generowania, przeglądania i edycji planu koszykarskiego. UX podobny do Plan → Plan siłowy, lecz logika i pola specyficzne dla koszykówki. Po wygenerowaniu główną treścią jest czytelny harmonogram: tygodnie, dni, sesje, drille, parametry i szczegóły. Nie powielać dużych kart analitycznych dashboardu Sport (pełne uzasadnienia priorytetów, jakość danych, postęp całego cyklu).

### Sport → Plan rozwoju
Niezależny dashboard monitorowania rozwoju, bez edycji harmonogramu. Pokazuje cel i etap cyklu, priorytety i ich uzasadnienie, postępy, realizację, wnioski, rekomendacje, brakujące dane oraz oczekujące sugestie adaptacji. Każdy wskaźnik musi mieć krótkie objaśnienie i jednoznaczną definicję.

### Trening
Pozostaje wspólnym miejscem rozpoczęcia, wykonania i logowania sesji siłowych i koszykarskich. Nie tworzyć drugiego loggera w Plan ani Sport.

## 2. Kreator i priorytety

Automatycznie wykorzystać aktualne dane z Profilu, ocen/testów, drillów, meczów/Box Score, historii, celów, dostępności i regeneracji. Pokazać źródła, okres danych, braki, świeżość i pewność. Nie pytać ponownie o wiarygodne zapisane dane i nie wymyślać wartości przy brakach.

Uzgodnione 10 kategorii priorytetów:
1. Rzuty wolne.
2. Catch & Shoot i rzut za trzy.
3. Rzut z półdystansu.
4. Rzut po koźle.
5. Finishing — wykończenie akcji.
6. Ball handling — kontrola piłki.
7. Passing & Playmaking — podania i kreowanie gry.
8. Obrona indywidualna.
9. Atletyka — szybkość, dynamika, wyskok i zmiana kierunku.
10. Decyzyjność i gra pod presją.

Kategorie muszą mieć odrębne cele, metryki i właściwe drille. Unikać podwójnego liczenia tej samej umiejętności. System proponuje wartość 1–10 dla każdej kategorii, uzasadnienie, źródła i poziom pewności. Użytkownik może zmienić każdą wartość. Ręczne zmiany nie mogą być po cichu nadpisywane przez adaptację. Przy niewystarczających danych kategoria ma być oznaczona jako nieoceniona/niepewna wraz z wyjaśnieniem, co warto zmierzyć. Pozycja zawodnika jest jednym z sygnałów, a nie sztywnym szablonem.

## 3. Dostępność osób i wymagania uczestników

Kreator powinien pozwalać określić liczbę osób dostępnych podczas indywidualnych aktywności dla każdego dnia tygodnia (liczba obejmuje użytkownika: `1` — trening samodzielny, `2` — w parze, `3`, `4`, `5+` osób; przy wielu aktywnościach indywidualnych w jednym dniu ustawienie dnia pełni rolę domyślną z możliwością zróżnicowania). Treningi drużynowe, gry 5 na 5 i mecze zachowują dotychczasową semantykę i nie wymagają podawania liczby osób.

Katalog drillów opisuje rzeczywiste wymagania uczestników na podstawie instrukcji wykonania i sprzętu:
- `solo` — możliwe do wykonania samodzielnie (w tym np. podania o ścianę);
- `partner` — wymagają co najmniej drugiej osoby (min. 2 osoby);
- `group` — wymagają większej grupy (np. 3+ osoby dla 2v1 lub 4+ dla shell defense);
- `solo_or_partner` — posiadają jawny, sensowny wariant solo oraz wariant z partnerem.

Generator dobiera wyłącznie drille i warianty możliwe do wykonania przy zadeklarowanej liczbie osób. Jeśli w danym dniu użytkownik trenuje sam (`1 osoba`), nie może otrzymać ćwiczeń wymagających partnera bez wariantu solo; w przypadku braku pasującego drilla nie zastępuje go przypadkowym ćwiczeniem z innej kategorii, lecz raportuje brak w uwagach wiarygodności planu. Musi być jasne, co robi partner lub grupa i jaki wariant obowiązuje.

## 4. Trudność i zamiana drillów

Docelowe poziomy trudności: **łatwy, średni, trudny**. Nie tworzyć sztucznych trzech wariantów dla każdego drilla. Każdy wariant musi być rzeczywistą, zweryfikowaną progresją odpowiednią do celu i mechaniki ćwiczenia. Przykładowo rzut za trzy może progresować przez ruch przed rzutem, szybkość decyzji, rodzaj podania lub presję obrońcy — zależnie od drilla i dostępnych warunków.

Użytkownik może zmienić poziom/variant konkretnego drilla albo zamienić drill. Zamiennik powinien zachować możliwie ten sam cel i pasować do priorytetu, poziomu, partnera, miejsca, sprzętu, czasu i obciążenia. Pokazać krótki powód dopasowania. Jeśli drill nie ma zweryfikowanych wariantów, nie udawać, że ma trzy poziomy; zaproponować odpowiedni zamiennik.

Edycja przyszłych aktywności nie może zmieniać historii ani snapshotów już rozpoczętych/wykonanych sesji. Zmiana musi zachować kanoniczne ID wariantu i prawidłowy schemat metryk.

## 5. Cykl 4–8 tygodni i adaptacja tygodniowa

Generator tworzy wielotygodniowy cykl (zwykle około 6 tygodni, docelowo 4–8). Użytkownik widzi cały horyzont i etapy, ale największa szczegółowość dotyczy bieżącego/najbliższego tygodnia. Co tydzień system analizuje nowe dane i proponuje dostosowanie kolejnego tygodnia.

Uwzględnia:
- wykonanie zaplanowanych i dodatkowych aktywności (rozróżniając je);
- wyniki drillów, liczbę prób, jakość i trendy;
- wyniki meczów oraz transfer umiejętności z treningu do meczu;
- nadchodzące mecze, treningi drużynowe, sparingi i 5 na 5;
- dostępność, czas, partnera, sprzęt i miejsce;
- obciążenie i dostępne sygnały regeneracji;
- cele, ręczne zmiany i wcześniejsze decyzje użytkownika.

Adaptacja ma być stopniowa i zachowywać ciągłość. Nie przebudowywać planu o 180 stopni z powodu jednego słabego treningu, pojedynczego wyniku lub chwilowego wahania. Brak logu nie oznacza niepowodzenia ani zerowego wyniku.

### Progresja/regresja trudności
Jeśli zawodnik konsekwentnie spełnia kryteria jakości w kolejnych porównywalnych sesjach, system może zasugerować trudniejszy wariant. Jeśli wielokrotnie nie spełnia kryteriów lub pojawiają się wiarygodne sygnały nadmiernej trudności, może zasugerować łatwiejszy wariant lub inną metodę. Nie podejmować decyzji na podstawie samego procentu skuteczności bez uwzględnienia prób, typu drilla, trudności, presji i kontekstu. Kryteria są specyficzne dla drilla. Jeden dobry wynik nie wystarcza do automatycznej progresji.

### Kontekst meczu i przeciwnika
System może brać pod uwagę nadchodzącego rywala i jego tendencje (np. słaba obrona obręczy, sposób krycia rzutu za trzy), jeśli pochodzą z obsługiwanych pól lub wiarygodnego źródła. Oddzielać obserwacje użytkownika od potwierdzonych danych; zachować źródło i poziom pewności. Taki kontekst może zmienić akcenty tygodnia, ale nie może bezpodstawnie wyprzeć długoterminowych priorytetów ani gwałtownie przebudować cyklu. Nie tworzyć rozbudowanego scoutingu, zanim aktualny model meczu nie zostanie sprawdzony i rozszerzenie nie będzie uzasadnione.

## 6. Sugestie wymagające decyzji użytkownika

Ważne zmiany (poziom drilla, zamiana, objętość/częstotliwość, priorytet lub układ tygodnia) przedstawiać jako sugestie zawierające:
1. proponowaną zmianę i termin;
2. konkretne uzasadnienie i dane;
3. poziom pewności i ograniczenia;
4. akcje **Akceptuj** i **Odrzuć**.

Akceptacja stosuje dokładnie opisaną zmianę do przyszłego planu i zachowuje historię. Odrzucenie nie stosuje zmiany i zapisuje decyzję; identyczna sugestia nie powinna wracać natychmiast. System może wrócić do tematu po pojawieniu się nowych danych. Nie pokazywać powiadomień bez konkretnej wartości. Ręczne decyzje użytkownika mają pierwszeństwo, dopóki użytkownik ich nie zmieni.

## 7. Definicje i poprawność wskaźników dashboardu

Wszystkie wskaźniki muszą mieć jedną, testowalną definicję:
- **Postęp cyklu/horyzontu:** jawnie określić, czy oznacza upływ czasu, ukończone etapy czy spełnione kryteria. Nie mieszać tych pojęć w jednym nieopisanym procencie.
- **Realizacja planu:** licznik i mianownik dotyczą zaplanowanych aktywności o określonym statusie i zakresie dat. Aktywności poza planem nie zwiększają procentu realizacji.
- **Ukończone sesje:** wyjaśnić zakres dat i czy chodzi o sesje zaplanowane i ukończone.
- **Zapisy drillów:** odróżnić ukończone sesje od zapisanych wyników drillów i poprawnie łączyć je z planem.
- **Aktywne w tym tygodniu:** wyjaśnić, czy chodzi o aktywności zaplanowane, rozpoczęte czy wykonane.
- **Poza planem:** pokazywać oddzielnie; dane mogą zasilać analizę umiejętności, ale nie realizację planu.
- **Najbliższe aktywności:** ukończone/anulowane/przeszłe mecze nie mogą być wyświetlane jako przyszłe. Korzystać z kanonicznego statusu i daty meczu.

Wskaźniki mają mieć krótkie objaśnienia w UI (opis/tooltip/szczegóły). Nie duplikować odmiennych definicji między Plan i Sport.

## 8. Integralność danych

- Planowane dane, snapshot rozpoczętej sesji i faktyczne wykonanie pozostają odrębne.
- Edycja przyszłych aktywności nie zmienia historii.
- Adaptacja jest jawna, wersjonowana i możliwa do odtworzenia.
- Akceptacja sugestii jest atomowa i odporna na ponowienie; odrzucenie nie może zastosować zmiany.
- Nie nadpisywać ręcznych preferencji po cichu.
- Nie logować metryk nieobsługiwanych przez typ drilla.
- Przy brakujących lub sprzecznych danych wstrzymać konkretną rekomendację i wyjaśnić powód.

## 8a. Szczegółowy podgląd drillów, eksport diagnostyczny i kontrola pokrycia priorytetów

- **Szczegółowy podgląd każdego drilla w `Plan → Plan sportowy`:** kliknięcie dowolnego drilla w harmonogramie otwiera modal szczegółów bez opuszczania widoku planu. Dane pochodzą wyłącznie z kanonicznego katalogu (`app/sports/drills.py`) połączonego z zapisanym wariantem i parametrami sesji w planie (bez duplikowania opisów w UI i bez wymyślania brakujących pól). Jeżeli generator zastosował wariant `solo` dla drilla `solo_or_partner`, widok prezentuje instrukcję wariantu solo jako instrukcję główną przed ogólnymi krokami bazowymi.
- **Eksport diagnostyczny planu:** w `Plan → Plan sportowy` dostępny jest przycisk pobrania pełnego raportu diagnostycznego (kanoniczny **JSON** oraz czytelny **TXT**) obejmującego: informacje o planie i harmonogramie, dane wejściowe generatora, wszystkie 10 kategorii priorytetów, pełne dane kanoniczne wybranych drillów oraz diagnostykę generatora. Eksport jest operacją wyłącznie do odczytu i nie modyfikuje planu ani historii.
- **Rozróżnienie danych zapisanych od odtworzonych w eksporcie:** raport jawnie rozgranicza dane zapisane w `plan_json` w chwili generowania (`saved_in_plan`), dane uzupełnione z aktualnego katalogu drillów (`enriched_from_current_catalog`) oraz bieżący kontekst odczytany z bazy (`current_db_state`), a brakujące pola (np. w starszych planach) oznacza wprost jako brakujące.
- **Kontrola pokrycia priorytetów w harmonogramie i cyklu:** raport diagnostyczny weryfikuje pokrycie wszystkich 10 kategorii priorytetów (w tym `three_point` — Catch & Shoot i rzut za trzy) w harmonogramie bieżącego tygodnia oraz rozkład drillów według kategorii umiejętności. Brak pokrycia priorytetu jest raportowany z konkretnym powodem (np. brak pasujących drillów dla warunków/liczby osób lub ograniczenie budżetu czasu/rotacji sesji), bez sztucznego wymuszania kategorii wbrew priorytetom.

## 9. Kolejność wdrażania

Po krótkiej inspekcji aktualnego repozytorium i potwierdzeniu istniejących fundamentów realizować zakres etapami:
1. Poprawność i czytelność obecnych ekranów/danych: dashboard, definicje wskaźników, statusy meczów i harmonogramu, rozdział dashboardu od planu.
2. Kreator i priorytety: 10 kategorii, automatyczne rekomendacje z pewnością/uzasadnieniem, ręczna korekta, dostępność partnera.
3. Katalog drillów: klasyfikacja wymagań uczestników (`solo`, `partner`, `group`, `solo_or_partner`) i zweryfikowane warianty.
4. Kolejne etapy rozwoju: widok szczegółów drillów, edycja i zamiana pojedynczych ćwiczeń w planie oraz pomiar czasu wykonania drillów (stoper / rzeczywisty czas treningu).
5. Cotygodniowa adaptacja wyników, obciążenia, meczów i regeneracji.
6. Sugestie z akceptacją/odrzuceniem.
7. Kontekst przeciwnika po sprawdzeniu istniejących danych meczowych.

Nie łączyć wszystkich etapów w jeden prompt/implementację. Kolejność można skorygować po inspekcji kodu, ale nie wolno tworzyć duplikatów istniejących mechanizmów.

## 10. Kryteria ukończenia

- Plan sportowy jest przejrzystym kreatorem i harmonogramem, a Plan rozwoju niezależnym dashboardem.
- Priorytety są proponowane na podstawie danych, uzasadnione i możliwe do ręcznej korekty.
- Użytkownik może określić dostępność partnera, a generator dobiera zgodne warianty.
- Drille mają sensowne, zweryfikowane warianty trudności lub odpowiednie zamienniki.
- Zamiana drilla/poziomu nie narusza historii.
- Cykl 4–8 tygodni adaptuje przede wszystkim kolejny tydzień i zachowuje ciągłość.
- Progresja/regresja wynika z trendów i kryteriów właściwych dla drilla.
- Wiarygodny kontekst nadchodzącego meczu wpływa proporcjonalnie na akcenty tygodnia.
- Sugestie zawierają uzasadnienie i wymagają decyzji użytkownika.
- Wskaźniki dashboardu mają spójne, wyjaśnione definicje.
- Przepływ Plan → Trening → historia → analiza → adaptacja zachowuje integralność danych.

**Zasada końcowa:** plan ma być wystarczająco stabilny, aby budować umiejętności, i wystarczająco elastyczny, aby reagować na rzeczywiste wyniki, dostępność, obciążenie oraz kontekst meczu — bez gwałtownych, nieuzasadnionych zmian.
