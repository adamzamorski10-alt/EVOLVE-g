# EVOLVE — Docelowa wizja produktu i architektura UX

**Status:** zatwierdzony kierunek produktowy; dokument nadrzędny dla przyszłego UX i kolejności rozwoju  
**Data aktualizacji:** 2026-12-17  
**Repozytorium:** `adamzamorski10-alt/EVOLVE-g`  
**Baza kodu:** `main`, commit `be341b5a8c266a0ed833cc6edb2fcd3cc5966f80`  
**Powiązane dokumenty:** [Product Plan](../EVOLVE_PRODUCT_PLAN.md), [Current State](EVOLVE_CURRENT_STATE.md), [Strength Training Direction](STRENGTH_TRAINING_SYSTEM_DIRECTION.md)

> Ten dokument zapisuje uzgodniony docelowy kierunek EVOLVE. Opisuje wizję i priorytety, a nie deklaruje, że wszystkie wymienione funkcje już istnieją. Przed implementacją należy sprawdzić aktualny kod, modele, API i UI. Nie wolno tworzyć drugiego systemu, jeśli odpowiednia funkcjonalność już istnieje.

---

## 1. Tożsamość produktu

EVOLVE ma być osobistym centrum zarządzania rozwojem fizycznym i sportowym, ze szczególnym naciskiem na:

1. trening siłowy i rozwój siły/mięśni;
2. koszykówkę i rozwój umiejętności koszykarskich;
3. koordynację obciążeń, harmonogramu i regeneracji;
4. rejestrowanie rzeczywiście wykonanej pracy;
5. analizę postępów i rozsądną adaptację kolejnych planów.

**Koszykówka jest jedynym sportem objętym obecnym kierunkiem produktu.** Nie budujemy teraz ogólnej platformy dla wielu dyscyplin. Architektura może pozostać rozszerzalna, ale nie należy implementować abstrakcji multi-sport bez konkretnej potrzeby.

Podstawowy cykl:

`PROFILE → PLAN → TODAY → TRAINING → LOGS → HISTORY → PROGRESS → ADAPTATION → NEXT PLAN`

Rdzeń ma działać deterministycznie i bez zewnętrznego AI. AI może później wspierać import, analizę i interakcję, ale nie może zastępować wiarygodnych danych, walidacji ani reguł bezpieczeństwa.

## 2. Docelowa nawigacja

Preferowany układ responsywny:
- **desktop:** stały lub zwijany boczny pasek nawigacji;
- **telefon:** dolna nawigacja dla najważniejszych obszarów, a pozostałe pozycje w menu/sekcji „Więcej”;
- zachować spójność na tabletach i nie zmniejszać funkcjonalności mobilnej.

Docelowe główne sekcje:

| Sekcja | Rola | Podsekcje / zawartość |
|---|---|---|
| **Dziś** | Dashboard i punkt startowy dnia | Check-in, dzisiejszy harmonogram, skróty do rozpoczęcia sesji, podsumowanie aktywności, najważniejsze sygnały |
| **Plan** | Planowanie i harmonogram | Plan tygodniowy, generator planu siłowego, zapisane/aktywne plany; w przyszłości import planu |
| **Trening** | Wykonywanie i rejestrowanie sesji | Dostępne sesje, aktywna sesja, historia/logi; rozróżnione tryby siłowy i koszykarski |
| **Sport** | Rozwój koszykarski | Profil koszykarski, ocena umiejętności, plan koszykarski, obszary treningowe, wyniki i logi |
| **Postępy** | Analiza zmian | Przegląd, siła, koszykówka, sylwetka/pomiary, raporty i trendy |
| **Biblioteka** | Katalog zasobów EVOLVE | Ćwiczenia siłowe, drille koszykarskie, później posiłki i inne zasoby |
| **Odżywianie** | Rejestrowanie i wsparcie żywieniowe | Posiłki, produkty, makroskładniki, analiza i sugestie |
| **Regeneracja** | Gotowość i obciążenie | Check-iny, sen, zmęczenie, bolesność, trendy i rekomendacje |
| **Profil** | Dane i ustawienia użytkownika | Dane osobowe, cele, doświadczenie, sprzęt, dostępność, preferencje i ustawienia |

Nie wszystkie sekcje muszą być widoczne od razu. Nawigacja może ujawniać moduły stopniowo, gdy są użyteczne. Nie należy tworzyć pustych, niedziałających zakładek tylko po to, aby zapełnić menu.

## 3. Dziś — dashboard dnia

Dziś ma odpowiadać na pytania: co jest zaplanowane, co powinienem zrobić, co już wykonałem i czy są istotne informacje wpływające na dzisiejszy dzień.

Docelowe elementy:
- podsumowanie dnia i najważniejsze wskaźniki;
- planowane treningi siłowe i koszykarskie;
- szybkie rozpoczęcie odpowiedniej sesji;
- status realizacji zaplanowanych aktywności;
- podgląd odżywiania i aktywności, jeśli dane są dostępne;
- skrócone sygnały regeneracji;
- poranny check-in lub informacja o jego uzupełnieniu;
- nadchodzące aktywności.

### Check-in — krytyczny kontrakt danych

Check-in pozostaje szybkim elementem Dziś, ale jego historia i analiza należą również do Regeneracji. Przed zmianami UI należy zweryfikować istniejący przepływ end-to-end:
1. jakie pola użytkownik faktycznie wypełnia;
2. czy dane są walidowane i trwale zapisywane dla właściwego użytkownika i daty;
3. czy odświeżenie strony nie gubi danych i czy nie tworzy niezamierzonych duplikatów;
4. czy Recovery rzeczywiście odczytuje te same zapisane wartości;
5. czy stan braku danych jest odróżniony od dobrego samopoczucia;
6. czy sygnały wpływają na decyzje w sposób ograniczony i wyjaśnialny.

Nie zakładać, że check-in działa poprawnie tylko dlatego, że istnieje formularz lub endpoint.

## 4. Plan — harmonogram całej aktywności

Plan nie jest wyłącznie generatorem siłowym. Jest wspólnym harmonogramem treningów i odpoczynku.

### Plan tygodniowy
- prezentuje wszystkie zaplanowane sesje siłowe i koszykarskie;
- pozwala przeglądać tydzień i szczegóły dnia;
- rozróżnia trening siłowy, trening koszykarski, odpoczynek i inne ręcznie dodane aktywności;
- pozwala użytkownikowi dodawać, przesuwać, edytować i usuwać zaplanowane aktywności;
- wspiera dzień z treningiem siłowym i koszykarskim;
- pokazuje konflikty i ostrzeżenia dotyczące czasu, dostępności, sprzętu oraz obciążenia.

**EVOLVE proponuje harmonogram, użytkownik zachowuje kontrolę i może go swobodnie zmieniać.** System nie powinien bez pytania nadpisywać ręcznych zmian użytkownika.

### Generator planu siłowego
Obecny generator pozostaje bazą. Należy poprawiać jego użyteczność i prezentację, nie pisać go ponownie bez dowodu, że obecna architektura blokuje istotną funkcję.

W przyszłości można rozważyć tryby generowania lub warianty planu, ale nie należy dodawać opcji A/B/C, jeśli tworzą pozorny wybór, obniżają jakość lub komplikują proces. Preferowany jest jeden mocny, dobrze uzasadniony plan, ewentualnie z alternatywami wtedy, gdy istnieje realny kompromis (np. czas, sprzęt, dostępność).

### Import planu — funkcja późniejsza
Wartościowy pomysł do rozważenia po domknięciu podstawowego przepływu:
- użytkownik wybiera „Importuj plan”;
- EVOLVE wyświetla instrukcję i przygotowany prompt do skopiowania do ChatGPT lub innego AI;
- AI pomaga przekształcić dostarczony przez użytkownika plan do jawnego, wersjonowanego formatu wymiany;
- użytkownik wkleja tekst lub przesyła plik do EVOLVE;
- EVOLVE waliduje strukturę, ćwiczenia, sprzęt, częstotliwość, objętość, czas i bezpieczeństwo;
- użytkownik widzi podgląd przed zapisaniem.

AI nie powinno bezpośrednio zapisywać niezweryfikowanego planu. Import musi być odporny na błędne, niepełne i niebezpieczne dane.

Dodatkowo EVOLVE może oceniać plan w kilku jawnych wymiarach (np. dobór ćwiczeń, objętość, rozkład, intensywność, regeneracja, praktyczność), z uzasadnieniem i poziomem pewności. Ocena 1–10 nie może udawać obiektywnej prawdy ani zastępować ostrzeżeń. Sugestie zmian powinny być opcjonalne i zatwierdzane przez użytkownika.

### Rozdzielenie `Plan → Plan sportowy` i `Sport → Plan rozwoju` (2026-12-30)
- **`Plan → Plan sportowy`** jest centrum konfiguracji i zarządzania koszykarskim planem rozwoju (analogicznie do `Plan → Plan siłowy`): przegląd danych wejściowych, wybór i modyfikacja priorytetów, konfiguracja dostępności i rodzajów aktywności, generowanie planu, edycja harmonogramu oraz przegląd/zatwierdzanie adaptacji na wspólnym modelu `BasketballDevelopmentPlanDB`.
- **`Sport → Plan rozwoju`** jest osobnym dashboardem rozwoju koszykarskiego zawodnika (read-only wobec konfiguracji planu): prezentuje status cyklu, główny cel, aktualny tydzień i horyzont, priorytety z uzasadnieniem, postępy realizacji, najbliższe aktywności, rekomendacje, brakujące dane i oczekującą adaptację; przy braku planu prowadzi CTA do `Plan → Plan sportowy`.
- **`Trening`** pozostaje wspólnym miejscem wykonywania sesji siłowych i koszykarskich powiązanych z aktywnym planem.

## 5. Trening — wykonanie zaplanowanych sesji

Zakładka Trening jest miejscem rozpoczęcia i prowadzenia sesji. Użytkownik wybiera sesję dostępną na dany dzień — siłową lub koszykarską. Jeśli zaplanowano obie, może wybrać kolejność i rozpocząć każdą niezależnie.

### Wspólny szkielet sesji
- start, pauza/wznowienie i zakończenie;
- zapis postępu w trakcie, aby przerwanie strony nie utraciło wykonania;
- snapshot planu na moment rozpoczęcia;
- status zaplanowano / rozpoczęto / ukończono / pominięto / zmodyfikowano;
- notatki i subiektywna ocena trudności/zmęczenia;
- podsumowanie po zakończeniu;
- historia rzeczywistego wykonania.

### Logger siłowy
Specjalistyczne pola m.in.:
- ćwiczenie i instrukcja;
- serie, ciężar, powtórzenia, RIR/RPE;
- poprzednie wyniki i proponowany ciężar;
- timer przerw;
- zamiana/pominięcie ćwiczenia;
- komentarz do serii lub ćwiczenia.

Planowane wartości i wykonane wartości muszą być przechowywane oddzielnie. Jeśli plan zakłada 10 powtórzeń, a wykonano 8, historia ma zachować 8.

### Logger koszykarski
Osobny widok i typy wyników, dopasowane do drillów. Przykładowo:
- rzuty: liczba prób i trafień, dystans/strefa, typ rzutu;
- rzuty osobiste: próby i trafienia;
- kozłowanie: czas, poziom/rodzaj drillu, błędy lub utraty kontroli piłki;
- wykończenie: próby, trafienia, wariant i strona/ręka;
- atletyka: wynik testu lub ćwiczenia, np. czas, wysokość/skok, liczba powtórzeń.

Nie każde pole musi być wymagane. Definicja danych zależy od typu drillu; wymagane są tylko informacje niezbędne do sensownej analizy. Pozostałe mogą być opcjonalne.

### Dodatkowa aktywność poza planem
Użytkownik może dodać spontaniczną aktywność lub pojedynczy wynik bez tworzenia pełnej zaplanowanej sesji (np. samodzielna seria rzutów osobistych). Takie wpisy mają być oznaczone jako wykonane poza planem, ale mogą zasilać historię i postępy. Nie mogą być automatycznie utożsamiane z pełną sesją.

## 6. Sport — na razie tylko koszykówka

Zakładka Sport może docelowo mieć pasek wyboru dyscyplin, ale obecnie udostępnia wyłącznie koszykówkę. Nie budować teraz innych sportów.

### Profil koszykarski
Profil sportowy rozszerza główny profil. Nie dubluje wzrostu, wieku i innych danych osobowych. Jeżeli kluczowe dane ogólne są nieuzupełnione, EVOLVE wskazuje brak i prowadzi do odpowiedniego miejsca w Profilu.

Dane specyficzne dla koszykówki mogą obejmować:
- pozycję lub preferowane role (z możliwością wyboru więcej niż jednej, jeśli to uzasadnione);
- doświadczenie i kontekst gry;
- ocenę umiejętności i pewności w poszczególnych obszarach;
- mocne strony i obszary do poprawy;
- wyniki testów sportowych, np. wyskok, zasięg lub inne pomiary, jeśli są dostępne;
- cele krótko- i długoterminowe.

Nie wymuszać pozornie precyzyjnych pomiarów, których użytkownik nie zna. Można oznaczać dane jako nieznane lub niezmierzone.

### Personalizacja według pozycji
Pozycja ma wpływać na priorytety, nie narzucać sztywnego stereotypowego planu. Przykładowo:
- rozgrywający: prowadzenie piłki, podania/decyzje, rzuty i kreowanie gry;
- rzucający: rzuty, poruszanie bez piłki, kozłowanie i wykończenie;
- niski skrzydłowy: wszechstronność, rzuty, wykończenie, obrona i atletyka;
- silny skrzydłowy/center: gra blisko kosza, zbiórki, wykończenie, obrona i mobilność.

Indywidualne słabości i cele użytkownika mogą być ważniejsze niż typowe priorytety danej pozycji. Pozycja jest jednym z sygnałów, a nie jedynym kryterium.

### Pierwszy zakres treningu koszykarskiego
Priorytetowe obszary:
1. rzuty;
2. kozłowanie / ball handling;
3. wykończenie akcji;
4. atletyka (szybkość, zwinność, wyskok i odpowiednio dobrana sprawność).

Obrona, podania, decyzje taktyczne i pozostałe elementy mogą być dodawane później. Nie rozbudowywać wszystkiego równocześnie.

## 7. Postępy

Jedna zakładka z czytelnymi podzakładkami:
- **Przegląd** — najważniejsze zmiany i wnioski;
- **Siła** — ćwiczenia, ciężary, powtórzenia, trendy i rekordy;
- **Koszykówka** — skuteczność i wyniki poszczególnych umiejętności/drilli;
- **Sylwetka** — masa i pomiary, jeśli użytkownik je rejestruje;
- **Raporty** — podsumowania okresowe i trendy.

Wykresy mają pomagać rozumieć zmianę, nie być dekoracją. Każdy wskaźnik musi pokazywać jednostkę, zakres czasu, liczbę obserwacji i — gdy to istotne — jakość/kompletność danych. Nie porównywać wyników, które nie są porównywalne.

## 8. Biblioteka

Wspólny katalog treści EVOLVE:
- ćwiczenia siłowe;
- drille koszykarskie;
- w przyszłości posiłki, produkty i inne zasoby.

Każdy wpis powinien mieć stabilny identyfikator, opis, kategorie i metadane potrzebne do filtrowania oraz planowania. Dla ćwiczeń/drilli warto docelowo udostępnić instrukcje, typowe błędy, warianty i sprzęt. Zdjęcia, krótkie klipy demonstracyjne lub zaufane materiały instruktażowe (np. YouTube) są wartościowym ulepszeniem, ale nie są priorytetem przed sprawnym loggerem i historią. Media powinny być przypisane do konkretnego wpisu, sprawdzone i nie mogą spowalniać podstawowego użycia.

## 9. Odżywianie i Regeneracja — osobne moduły, później

### Odżywianie
Docelowo rejestrowanie posiłków i produktów, baza produktów, skanowanie kodów kreskowych (EAN/UPC; nie zakładać, że standardowy produkt ma QR), makroskładniki, analiza i elastyczne sugestie. System może wskazywać powtarzające się niedobory energii lub makroskładników na podstawie wystarczających danych. Nie może wyciągać mocnych wniosków z niepełnego logowania ani narzucać restrykcyjnej diety. Użytkownik zachowuje wybór i kontrolę.

### Regeneracja
Osobna sekcja dla check-inów, snu, zmęczenia, bolesności, gotowości i trendów. Check-in może być wprowadzany na Dziś, ale pełna historia i analiza należą do Regeneracji.

### Zmęczenie i decyzje treningowe
EVOLVE powinno odróżniać:
- zaplanowane obciążenie;
- rzeczywiście wykonane obciążenie;
- subiektywne zmęczenie po sesji;
- poranną gotowość i sen;
- długoterminowy trend i niepewność danych.

Nie obniżać automatycznie trudności każdej kolejnej sesji tylko dlatego, że wcześniej wystąpiło zmęczenie. Jednorazowy sygnał nie powinien powodować nadmiernej reakcji. Decyzje mają być proporcjonalne, wyjaśnialne, ograniczone i uwzględniać rodzaj następnej aktywności. Brak danych nie oznacza dobrej regeneracji.

## 10. Zasady nadrzędne architektury i UX

1. **Jedno źródło prawdy:** wspólny profil, harmonogram, historia i identyfikatory zasobów; nie duplikować danych między modułami.
2. **Planowane ≠ wykonane:** zachować snapshot planu i oddzielny zapis rzeczywistego wykonania.
3. **Wspólny scheduler:** trening siłowy i koszykarski współdzielą kalendarz, dostępność i kontekst obciążenia.
4. **Specjalistyczne loggery:** wspólne zarządzanie sesją, różne schematy wyników odpowiednie dla aktywności.
5. **Provenance i jakość danych:** wiedzieć, skąd pochodzi wynik, kiedy został zapisany i czy jest kompletny.
6. **Bez cichego nadpisywania:** zmiany planu i adaptacje powinny być widoczne, wersjonowane i — jeśli istotne — zatwierdzane przez użytkownika.
7. **Mobile-first execution:** plan można wygodnie analizować na komputerze, ale aktywny trening musi być szczególnie wygodny na telefonie.
8. **Bez ślepych opcji:** nie dodawać wariantów, formularzy i wskaźników bez realnej wartości.
9. **Nie zakładać implementacji:** każdą istniejącą funkcję sprawdzić w kodzie i przepływie end-to-end.
10. **Bez wielkiego rewrite:** rozwijać istniejący system; przebudowa tylko wtedy, gdy jest uzasadniona konkretnym blokerem.

## 11. Kolejność rozwoju i bramki

### Priorytet 1 — Training Experience & Management
Najbliższy etap. Najpierw należy przeanalizować istniejący kod i przepływy, ponieważ repozytorium już zawiera część wykonania sesji, historii, progresji i adaptacji.

Cel użytkowy:
`PLAN → WYBÓR SESJI → START → LOGOWANIE → COMPLETE → HISTORIA → PODSUMOWANIE`

W tym etapie:
- doprowadzić Plan do czytelnego harmonogramu siłowego (bez przedwczesnego pełnego generatora koszykarskiego);
- doprowadzić Trening do niezawodnego rozpoczęcia, prowadzenia, zapisywania i kończenia sesji siłowej;
- potwierdzić trwałość danych, wznowienie i poprawność historii;
- poprawić użyteczność i UX rzeczywistego przepływu;
- nie rozwijać równolegle odżywiania, importu AI, biblioteki mediów ani rozbudowanego Sport.

**Bramka:** użytkownik może bez utraty danych przejść od aktywnego planu siłowego do ukończonej sesji, a następnie zobaczyć prawdziwy wynik w historii.

### Priorytet 2 — Postępy i progresja
Zintegrować istniejące logi z wiarygodnymi trendami i czytelnymi wnioskami. Nie budować kolejnego silnika progresji, jeśli obecny działa.

**Bramka:** zmiana wyniku w rzeczywistych sesjach jest poprawnie widoczna w historii i analizie; rekomendacje opierają się na wystarczających danych.

### Priorytet 3 — Koszykówka
Rozwijać profil koszykarski i pierwszy zestaw treningów: rzuty, kozłowanie, wykończenie, atletyka. Dodać specjalistyczny logger i możliwość rejestrowania aktywności poza planem.

**Bramka:** można zaplanować, wykonać, zapisać i porównać trening koszykarski, a dane są użyteczne w analizie.

### Priorytet 4 — Integracja obciążeń siłowych i koszykarskich
Wspólny harmonogram, konflikt sesji, rzeczywiste obciążenie, check-in i odpowiednia koordynacja kolejnych treningów.

**Bramka:** zmiana wykonanej aktywności i stanu regeneracji wpływa na sensowne, ograniczone rekomendacje bez nieuzasadnionego automatycznego obniżania każdego treningu.

### Priorytet 5 — UX i pozostałe moduły
Rozwijać Bibliotekę, Odżywianie i Regenerację, a także dashboard Dziś w oparciu o faktycznie dostępne dane.

### Priorytet 6 — Import planów i rozszerzenia
Import planu przez AI, ocena planów, materiały wideo/zdjęcia, rozbudowane raporty i inne rozszerzenia.

AI Manager i autonomiczne funkcje pozostają późniejszą warstwą.

## 12. Zarządzanie postępem projektu

Aby uniknąć błędnego koła i pracy bez widocznego efektu:
- każdy większy etap ma jeden mierzalny rezultat użytkowy;
- przed pracą sprawdzić, co już istnieje i co rzeczywiście blokuje rezultat;
- nie tworzyć kolejnych audytów, jeśli poprzedni dostarczył wystarczających informacji;
- testy dobierać do ryzyka i zakresu; szeroką regresję robić na bramkach, nie po każdej drobnej zmianie;
- co kilka istotnych zmian oceniać produkt na rzeczywistym przepływie użytkownika;
- utrzymywać krótkie statusy: co realnie poprawiono, co działa, co blokuje i jaki jest następny mierzalny krok;
- zamknąć etap, gdy jego kryteria użytkowe są spełnione, a nie dopiero wtedy, gdy nie da się znaleźć żadnego drobiazgu.

Każdy raport końcowy powinien odróżniać: **potwierdzone działanie, test automatyczny, statyczną analizę, hipotezę i nierozwiązane ograniczenie**.

## 13. Poza obecnym zakresem

Na teraz nie rozwijać:
- innych sportów niż koszykówka;
- pełnej taktyki zespołowej i analizy wideo;
- zaawansowanego AI Coach / AI Manager;
- marketplace, funkcji społecznościowych i gamifikacji;
- natywnych aplikacji mobilnych;
- automatycznego importu planów bez walidacji;
- dużego rewrite frontendu lub backendu.

---

**Najbliższy konkretny cel:** ukończyć użyteczny przepływ zarządzania i wykonywania treningu siłowego, wykorzystując istniejące mechanizmy repozytorium. Dopiero potem rozszerzyć ten sprawdzony fundament o koszykówkę.
