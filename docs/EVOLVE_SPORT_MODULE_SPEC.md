# EVOLVE — docelowa specyfikacja modułu Sport i powiązanych funkcji

> **Status:** zaakceptowana bazowa specyfikacja produktu  
> **Data zatwierdzenia:** 2026-12-19  
> **Zakres:** koszykówka; UX, funkcje, reguły domenowe, dane, integracje i kolejność wdrażania  
> **Zasada zmian:** dokument jest nadrzędnym punktem odniesienia dla rozwoju. Można go aktualizować na podstawie świadomych decyzji produktowych i zweryfikowanych ustaleń, ale nie należy odtwarzać projektu od zera ani po cichu pomijać zaakceptowanych wymagań.

Ten dokument utrwala zaakceptowany zamysł produktu. Nie jest raportem o aktualnym stanie implementacji. Opisane funkcje są kierunkiem docelowym, chyba że wyraźnie oznaczono je jako istniejące lub potwierdzone. Przed każdą implementacją należy sprawdzić aktualny kod, dokumentację, historię Git i działającą aplikację.

## 1. Wizja i zasady nadrzędne

EVOLVE ma stać się kompletnym systemem rozwoju koszykarskiego zawodnika: znać jego profil, rozumieć rzeczywiste umiejętności, analizować mecze i treningi, dobierać drille, prowadzić wielotygodniowy plan rozwoju i stopniowo dostosowywać go na podstawie wyników.

Najważniejsza zasada oceny: **rzeczywista gra jest kluczowym dowodem transferu umiejętności**. Wyniki drillów pokazują jakość wykonania w konkretnych warunkach i pomagają wyjaśnić rozwój, ale nie zastępują oceny meczowej.

Przykład: wysoka skuteczność rzutu za trzy w treningu i niska w meczach nie oznacza automatycznie, że przyczyną jest presja. EVOLVE powinien analizować próbę, dystans, typ rzutu, ruch, obronę, minuty i warunki, a następnie stawiać ostrożne hipotezy i proponować adekwatne ćwiczenia.

### Zasady obowiązujące w całym module

1. Dane muszą mieć jawne źródło, typ, datę, kontekst i — gdy ma to znaczenie — liczebność próby oraz poziom wiarygodności.
2. Brak danych oznacza „brak wystarczających danych”, a nie wynik zerowy ani arbitralną ocenę.
3. Nie wolno mieszać meczów, treningów, testów, pomiarów i samooceny w jedną nieoznaczoną statystykę.
4. Nie wyciągać daleko idących wniosków z pojedynczego wyniku lub małej próby.
5. Adaptacje mają być uzasadnione i proporcjonalne. Nie resetować całego planu bez potrzeby.
6. Użytkownik zachowuje kontrolę nad ważnymi zmianami planu i progresją trudności drillów.
7. Priorytetem jest użyteczność sportowa, jakość decyzji i bezpieczeństwo, a nie budowanie infrastruktury dla samej infrastruktury.
8. Aktualny zakres sportowy to wyłącznie koszykówka. Nie dodawać filtrów ani przepływów innych sportów.
9. Planowanie obciążenia musi uwzględniać treningi drużynowe, mecze, regenerację i bliskość meczu. Nie dokładać niepotrzebnej intensywności przed spotkaniem.
10. Użytkownik ma 16 lat: rekomendacje treningowe i obciążeniowe muszą być odpowiednie dla nastolatka, bez promowania maksymalnych prób, nadmiernych obciążeń ani ciągłego treningu do upadku.

## 2. Granice modułów i docelowa nawigacja

Nie należy utożsamiać zakładek Sport i Trening. Mają różne odpowiedzialności.

### 2.1. Główna zakładka Sport

Docelowe podzakładki:

1. **Przegląd** — centrum profilu zawodnika, statusu, celów i rekomendacji.
2. **Plan rozwoju** — indywidualny plan koszykarski na 4–8 tygodni z adaptacją tygodniową.
3. **Drille** — koszykarska biblioteka ćwiczeń, szczegóły, progresja i aktywności poza planem.
4. **Mecze** — terminarz, historia, szczegóły spotkań, Box Score, Shot Chart i analiza.

Sport odpowiada za rozwój koszykarski, planowanie, cele i analizę. Nie jest loggerem wykonywania sesji.

### 2.2. Postępy — osobna główna zakładka EVOLVE

Postępy pozostają osobnym miejscem kompleksowej analizy, również koszykarskiej. Sport może linkować do odpowiednich widoków Postępów, ale nie powinien tworzyć drugiego konkurencyjnego centrum analitycznego.

Docelowe podzakładki koszykarskie w Postępach:
1. Podsumowanie.
2. Rzuty.
3. Umiejętności.
4. Przygotowanie fizyczne.
5. Drille.
6. Porównanie okresów.

### 2.3. Profil — kanoniczny Profil koszykarski

Profil koszykarski powinien być osobną podzakładką w głównej zakładce Profil, a nie drugim niezależnym formularzem w Sport. Sport pokazuje podsumowanie profilu i zapewnia łatwy link/CTA do jego edycji.

Docelowa struktura Profilu:
- Dane podstawowe.
- Profil treningowy.
- Profil koszykarski.
- Preferencje i ustawienia.

Dane ogólne, takie jak wzrost, masa ciała, wiek i płeć, pochodzą z głównego profilu. Nie duplikować ich w profilu koszykarskim.

### 2.4. Trening — wykonywanie i logowanie

Zakładka Trening odpowiada za rzeczywiste wykonywanie sesji siłowych i sportowych: uruchomienie, przebieg, logowanie wyników, zakończenie i historię wykonania.

Przyszły logger koszykarski w Treningu powinien korzystać z planu rozwoju Sport i kanonicznego katalogu drillów. Nie może tworzyć drugiego, niezależnego źródła historii. Nie przenosić zarządzania rozwojem, terminarza ani analizy meczów do Treningu.

### 2.5. Integracja z treningiem siłowym

Docelowo plan koszykarski i siłowy powinny móc współpracować w zakresie obciążenia i priorytetów (np. rozwój siły górnej części ciała). Na obecnym etapie:
- przewidzieć możliwość integracji w architekturze;
- nie wdrażać teraz pełnej integracji generatorów;
- nie mieszać koszykarskiego planu rozwoju z aktualnym modułem planu siłowego.

## 3. Przegląd — centrum zawodnika

Ekran wejściowy Sport ma szybko odpowiadać:
- jakim zawodnikiem obecnie jestem;
- jakie są moje mocne strony;
- co najbardziej ogranicza mój rozwój;
- jak wyglądają ostatnie wyniki;
- nad czym powinienem teraz pracować.

### 3.1. Karta zawodnika

Pokazywać:
- imię i nazwisko;
- drużynę;
- pozycję główną i preferowane role;
- ligę/kategorię rozgrywkową, jeśli podane;
- numer koszulki, jeśli podany;
- ogólny poziom zawodnika, jeżeli istnieją wystarczające dane;
- główne cele.

Drużyna, numer koszulki, liga i kategoria są opcjonalne. Nie mogą blokować korzystania z modułu.

### 3.2. Ocena umiejętności

Docelowe obszary oceniane w skali 1–10:
- rzut za 3;
- rzut za 2 / półdystans;
- rzuty wolne;
- wykończenie;
- ball handling;
- podania i podejmowanie decyzji;
- obrona;
- atletyka (szybkość, zwinność, wyskok, kondycja).

Każda ocena, jeśli może być wiarygodnie wyliczona, powinna zawierać:
- wartość 1–10;
- trend;
- źródło danych;
- liczbę prób/obserwacji;
- zakres czasu;
- poziom wiarygodności.

Jeśli danych jest za mało, wyświetlić „brak wystarczających danych”. Nie tworzyć oceny na podstawie kilku przypadkowych prób. Ogólna ocena zawodnika nie może być prostą średnią ośmiu kategorii — wagi powinny zależeć od profilu, roli i celów.

Obecny historyczny system ocen (w tym skala 25–95, okno 90 dni i heurystyki liczebności prób) nie jest automatycznie uznany za docelowy. Kalibrację należy zaprojektować i zweryfikować merytorycznie; nie wystarczy zmienić etykiet na skalę 1–10.

### 3.3. Mocne i słabe strony

Wnioski mają być konkretne i oparte na kontekście. Przykład:
- mocna strona: rzuty wolne — dobra powtarzalność w ostatnich treningach i meczach;
- do poprawy: rzut za trzy — skuteczność meczowa wyraźnie niższa od treningowej;
- wniosek: warto rozwijać rzuty po ruchu, z obrońcą i pod presją czasu.

Nie generować etykiet wyłącznie na podstawie jednego procentu. Uwzględniać liczbę prób, okres, typ aktywności i jakość danych.

### 3.4. Mapa rzutów

Mapa ma być jednym z głównych elementów wizualnych. Filtry:
- treningi;
- mecze;
- wszystkie rzuty;
- konkretny okres;
- rzuty za 2, za 3 i osobiste (w zakresie, w jakim dane lokalizacyjne są dostępne).

Pokazywać:
- lokalizacje prób;
- trafienia i pudła;
- liczbę prób w strefie;
- skuteczność strefową;
- różnicę między treningiem i meczami.

Nie wyświetlać pozornie precyzyjnej mapy, jeżeli źródło zawiera tylko zagregowane dane bez lokalizacji pojedynczych rzutów. Widok musi jawnie wskazywać źródło i zakres danych.

### 3.5. Ostatnie wyniki i wydarzenia

Na Przeglądzie umieścić:
- ostatnie mecze i wyniki;
- ostatnie treningi koszykarskie;
- najbliższy mecz;
- aktualny tydzień planu rozwoju;
- najważniejszą rekomendację EVOLVE.

## 4. Profil koszykarski w głównej zakładce Profil

### 4.1. Tożsamość zawodnika

Pola:
- imię i nazwisko — zalecane, istotne przy dopasowaniu statystyk;
- drużyna — opcjonalna;
- numer koszulki — opcjonalny;
- liga i kategoria — opcjonalne;
- pozycja główna;
- pozycja dodatkowa / preferowana rola;
- dominująca ręka.

### 4.2. Parametry fizyczne i historia pomiarów

Wzrost i masa ciała pobierać z głównego profilu. Profil koszykarski przechowuje specjalistyczne pomiary:
- zasięg stojąc;
- zasięg dosiężny z wyskoku z miejsca;
- zasięg dosiężny z wyskoku z rozbiegu;
- wysokość wyskoku z miejsca;
- wysokość wyskoku z rozbiegu;
- opcjonalnie sprint i inne przydatne testy.

Rozróżniać wartości bezwzględne od wyliczonych:
- wysokość wyskoku = zasięg dosiężny minus zasięg stojąc, jeśli oba pomiary istnieją;
- nie traktować zasięgu stojąc jako wysokości wyskoku.

Każdy pomiar musi zachować datę, jednostkę i historię. Nowy pomiar nie może po cichu nadpisywać poprzedniego. Wyliczone wskaźniki powinny wskazywać, z których pomiarów wynikają.

### 4.3. Profil umiejętności i cele

Przechowywać:
- doświadczenie koszykarskie;
- samoocenę umiejętności, gdy brak obiektywnych danych (oznaczoną jako samoocena);
- cele krótkoterminowe;
- cele długoterminowe;
- preferowane obszary rozwoju.

### 4.4. Stopniowe uzupełnianie profilu

Nie blokować Sport, jeśli profil jest niekompletny. Pokazać brakujące dane i prostą ścieżkę uzupełnienia. Plan może powstać na podstawie dostępnych danych, a nieznane pomiary muszą pozostać oznaczone jako nieznane.

## 5. Plan rozwoju koszykarskiego

To odpowiednik modułu Plan, ale zaprojektowany specjalnie dla koszykówki. Docelowy cykl ma trwać 4–8 tygodni. Należy odróżnić długoterminowy kierunek rozwoju od szczegółowego planu konkretnego tygodnia.

### 5.1. Dane wejściowe

Przy tworzeniu i adaptacji planu EVOLVE analizuje:
- profil zawodnika;
- pozycję i rolę;
- dostępne pomiary fizyczne;
- wyniki testów;
- statystyki meczowe;
- statystyki treningowe;
- historię drillów;
- dotychczasowe obciążenie i regenerację;
- dostępność hali i boiska;
- treningi drużynowe;
- nadchodzące mecze;
- cele zawodnika.

Każdy sygnał musi być użyty tylko wtedy, gdy jest dostępny i ma odpowiednią jakość. Brak danych nie może być zastępowany wymyślonym wynikiem.

### 5.2. Automatyczne priorytety rozwoju

EVOLVE domyślnie proponuje priorytety na podstawie danych. Użytkownik może ręcznie zmienić każdy priorytet przed zatwierdzeniem planu.

Priorytety powinny wynikać z:
- wyników meczowych;
- porównania meczów z treningami;
- celów;
- roli na boisku;
- aktualnego poziomu umiejętności;
- trendów;
- liczebności i wiarygodności danych.

System ma pokazywać uzasadnienie i poziom pewności. Jeśli danych jest mało, powinien oznaczyć niepewność, zamiast udawać, że zna słabe strony zawodnika.

### 5.3. Harmonogram i dostępność

Użytkownik ustala:
- dni i godziny dostępności;
- halę lub boisko zewnętrzne;
- możliwość treningu indywidualnego;
- dostępny sprzęt;
- treningi drużynowe;
- znane terminy meczów.

Rozróżniać cztery rodzaje aktywności:
1. indywidualny trening koszykarski;
2. trening drużynowy;
3. mecz;
4. regeneracja / odpoczynek.

Plan musi uwzględniać czas do meczu i łączne obciążenie. Nie planować intensywnego treningu nóg dzień przed meczem tylko dlatego, że termin jest wolny.

### 5.4. Dwa poziomy planu

**Kierunek 4–8 tygodni:**
- główne cele;
- priorytety umiejętności;
- planowane etapy progresji;
- sposób oceny postępów.

**Szczegółowy tydzień:**
- dzień;
- rodzaj aktywności;
- konkretne drille;
- serie/powtórzenia/liczba prób;
- czas;
- poziom trudności;
- oczekiwany wynik lub kryterium;
- miejsce;
- uzasadnienie doboru.

Przykładowy układ tygodnia (wyłącznie ilustracyjny): ball handling + rzuty; trening drużynowy; odpoczynek; rzuty po koźle + wykończenie; lekka aktywacja; mecz; regeneracja i analiza. Rzeczywisty układ wynika z dostępności, kalendarza i obciążenia.

### 5.5. Adaptacja tygodniowa

Po tygodniu EVOLVE analizuje:
- planowane aktywności;
- faktycznie wykonane treningi;
- wyniki drillów;
- wyniki meczów;
- nadchodzące mecze;
- obciążenie i regenerację;
- aktualność priorytetów.

Następny tydzień ma być propozycją adaptacji istniejącego cyklu. Zachować elementy, które działają, i zmieniać tylko te, dla których istnieje uzasadnienie. Nie generować całego planu od zera co tydzień bez potrzeby.

Zmiany muszą mieć czytelne uzasadnienie i podgląd przed zatwierdzeniem. Nie wolno oznaczać aktywności jako wykonanej, jeśli jej nie wykonano.

### 5.6. Inteligentna progresja drillów

Progresja ma wynikać z kilku kolejnych wyników, powtarzalności i jakości wykonania, a nie z pojedynczego dobrego treningu.

Przykładowa progresja rzutu:
1. rzuty z miejsca bez obrońcy;
2. rzuty po podaniu;
3. catch-and-shoot z różnych pozycji;
4. rzuty po koźle;
5. rzuty po ruchu i zmianie kierunku;
6. rzuty pod presją czasu i z aktywnym obrońcą.

Po serii dobrych wyników EVOLVE proponuje trudniejszy wariant. Przy gorszych wynikach może zaproponować utrzymanie poziomu lub regresję. Użytkownik może:
- zaakceptować propozycję;
- pozostać na obecnym poziomie;
- cofnąć progresję;
- ręcznie zmienić trudność.

Nie awansować automatycznie po jednym dobrym wyniku. Uwzględniać również transfer umiejętności do gry.

## 6. Drille — profesjonalna biblioteka koszykarska

Obecny katalog 11 drillów jest niewystarczający. Docelowo powinna powstać szeroka biblioteka koszykarska, z progresywnymi poziomami trudności. Inspiracje metodyczne mogą obejmować Jr. NBA Instructional Curriculum, USA Basketball Player Development Curriculum i Basketball England Player Development Framework. Są to inspiracje do opracowania własnych treści, nie zgoda na kopiowanie chronionych materiałów.

### 6.1. Kategorie

- rzuty za 3;
- rzuty z półdystansu;
- rzuty wolne;
- rzuty po koźle;
- catch-and-shoot;
- ball handling;
- zmiany kierunku i tempa;
- wykończenie pod koszem;
- wykończenie kontaktowe;
- podania i podejmowanie decyzji;
- obrona;
- praca nóg;
- szybkość i zwinność;
- wyskok i przygotowanie atletyczne;
- ćwiczenia sytuacyjne i meczowe.

Nie trzeba wdrażać wszystkich kategorii jednocześnie, ale model katalogu powinien umożliwiać ich rozwój. Biblioteka Sport zawiera wyłącznie koszykówkę — bez filtrów dla innych sportów.

### 6.2. Kanoniczny rekord drilla

Każdy drill powinien mieć:
- unikalny, stabilny ID;
- nazwę;
- ilustrację lub materiał demonstracyjny, jeśli dostępny i legalny do użycia;
- cel ćwiczenia;
- rozwijane umiejętności;
- szczegółową instrukcję krok po kroku;
- miejsce wykonania (hala / boisko zewnętrzne);
- wymagany sprzęt;
- poziom trudności;
- czas trwania;
- serie i powtórzenia / liczbę prób;
- sposób mierzenia wyniku;
- kryteria zaliczenia i przejścia dalej;
- typowe błędy;
- łatwiejsze i trudniejsze warianty;
- powiązanie z umiejętnościami i celami.

Metryka wyniku zależy od drilla. Nie każdy drill jest procentem skuteczności: kozłowanie może mierzyć czas i liczbę błędów, wykończenie — trafienia/próby, a rzut — trafienia/próby i lokalizację.

### 6.3. Szczegóły drilla i historia

Widok drilla powinien pokazywać:
- średni wynik;
- najlepszy wynik;
- liczbę wykonanych treningów;
- liczbę prób;
- wykres postępu;
- ostatnie wyniki;
- aktualny poziom;
- rekomendację progresji;
- wyniki w kolejnych wariantach trudności.

Nie wyświetlać średniej ani najlepszego wyniku bez podania kontekstu liczby prób i rodzaju metryki.

### 6.4. Aktywności poza planem

Użytkownik musi móc uruchomić drill i wybrać „Zapisz wynik poza planem”.

Przykład: 50 rzutów wolnych, 38 trafień, 76%, data i opcjonalna notatka.

Taki wpis:
- trafia do wspólnej historii aktywności;
- aktualizuje odpowiednie statystyki, trendy i rekomendacje;
- jest oznaczony jako aktywność poza planem;
- nie może być liczony jako wykonanie zaplanowanej sesji.

## 7. Mecze — terminarz, historia i analiza

Mecz jest kompletnym rekordem sportowym, nie tylko wynikiem spotkania. Powinien zawierać dane obu drużyn, jeśli są dostępne, oraz szczegółowe dane użytkownika.

### 7.1. Główny ekran Mecze

Sekcje:
- nadchodzące mecze;
- rozegrane mecze / historia;
- bilans zwycięstw i porażek, jeśli dane są dostępne;
- średnie statystyki zawodnika, z podaniem zakresu i liczby spotkań;
- najbliższy mecz;
- ostatnie występy;
- najważniejsze wnioski z ostatnich spotkań.

Nie pokazywać przykładowych lub fikcyjnych danych jako rzeczywistych statystyk użytkownika.

### 7.2. Dodawanie przyszłego meczu

Pola:
- przeciwnik;
- data i godzina;
- miejsce;
- rozgrywki;
- opcjonalna drużyna i kategoria;
- opcjonalna charakterystyka przeciwnika;
- własne notatki.

Charakterystyka przeciwnika może obejmować:
- pressing na całym boisku;
- agresywną obronę;
- częste podwojenia;
- obronę strefową;
- fizyczną grę;
- dużą liczbę rzutów za 3;
- słabą obronę obwodu;
- silną grę pod koszem;
- szybkie kontry.

Są to obserwacje użytkownika, nie zweryfikowane fakty o przeciwniku. UI i analiza muszą zachować tę proweniencję.

### 7.3. Przygotowanie do rywala

EVOLVE może wykorzystać obserwacje o przeciwniku do zaproponowania przygotowania:
- pressing → drille ball handling pod presją;
- słaba obrona obwodu → catch-and-shoot;
- inne tendencje → odpowiednie drille i decyzje taktyczne.

Rekomendacje muszą uwzględniać poziom zawodnika, plan tygodnia, regenerację i czas do meczu. Nie tworzyć osobnego konkurencyjnego planu — rekomendacje mają trafiać do adaptacji tygodnia. Nie przeciążać zawodnika tuż przed spotkaniem.

### 7.4. Historia meczów

Każdy rozegrany mecz ma własną kartę z:
- przeciwnikiem;
- datą i rozgrywkami;
- wynikiem i statusem (wygrana/przegrana);
- podstawowymi statystykami zawodnika;
- dostępnością pełnego Box Score i Shot Chart.

Użytkownik musi móc wrócić do meczu w dowolnym momencie i zobaczyć zapisane dane oraz analizę.

### 7.5. Szczegóły pojedynczego meczu

Cztery główne sekcje:

**A. Podsumowanie**
- wynik spotkania;
- przeciwnik, data i miejsce;
- minuty na boisku;
- najważniejsze statystyki zawodnika;
- krótka analiza występu.

**B. Box Score**
- minuty;
- punkty;
- rzuty za 2 (trafione/próby/procent);
- rzuty za 3 (trafione/próby/procent);
- rzuty wolne (trafione/próby/procent);
- zbiórki ofensywne i defensywne oraz suma;
- asysty;
- bloki;
- przechwyty;
- straty;
- faule;
- efektywność.

Dodatkowo przełączanie widoku między statystykami zawodnika a statystykami obu drużyn, jeśli są dostępne.

**C. Shot Chart**
- mapa boiska;
- trafienia i pudła;
- strefy rzutowe;
- skuteczność i liczba prób w strefach;
- źródło danych i zakres;
- możliwość zestawienia z rzutami treningowymi.

**D. Analiza występu**
- co poszło dobrze;
- co wymaga poprawy;
- mocne i słabe strony;
- porównanie z wcześniejszymi występami;
- rekomendowane drille;
- wpływ na kolejny plan rozwoju.

Analiza ma uwzględniać minuty, liczbę prób, rolę, rodzaj rzutu i kontekst meczu. Nie wyciągać daleko idących wniosków z pojedynczego spotkania.

## 8. Import Box Score — DALK jako pierwszy wspierany format

Pierwszym oficjalnie wspieranym formatem importu jest tabela DALK. Użytkownik zwykle kopiuje tekst tabeli i wkleja go do EVOLVE; nie musi dostarczać legendy.

### 8.1. Oczekiwane kolumny DALK

`No, Player, Mins, Pts, 2PM, 2PA, 2P%, 3PM, 3PA, 3P%, FTM, FTA, FT%, DEF, OFF, REB, AST, BLK, STL, TO, PF, Eff`

Importer powinien mapować nazwy nagłówków na wewnętrzny schemat kanoniczny, a nie opierać się wyłącznie na pozycji kolumny. Rozpoznawać drużyny, graczy i wiersze Totals.

### 8.2. Przepływ importu

1. Użytkownik wkleja tabelę.
2. Parser deterministycznie rozpoznaje nagłówki, drużyny, zawodników, statystyki i Totals.
3. System mapuje dane na kanoniczny schemat Box Score.
4. Walidator sprawdza spójność liczb i sum.
5. System dopasowuje zawodnika do profilu.
6. UI pokazuje pełny podgląd, ostrzeżenia i błędy.
7. Użytkownik może skorygować niejednoznaczne pola.
8. Dopiero jawne potwierdzenie zapisuje mecz i statystyki.

Nie używać swobodnej interpretacji AI jako głównego parsera. Jeśli struktura jest nieczytelna lub niekompletna, nie zgadywać — pokazać problem i umożliwić korektę.

### 8.3. Walidacja

- błędy strukturalne, brak wymaganych danych, niepoprawne typy i niemożliwe wartości (w tym trafienia przekraczające próby) blokują podgląd i zapis;
- rozbieżności statystyczne, w tym REB względem DEF + OFF, punkty względem 2PM/3PM/FTM, procenty oraz Totals względem sumy zawodników, są ostrzeżeniami i same nie blokują podglądu;
- pokazać wszystkie rozbieżności z konkretnymi wartościami; nie poprawiać ich ani nie zastępować źródłowych Totals po cichu;
- przed zapisem z ostrzeżeniami wymagać jawnego potwierdzenia użytkownika;
- procenty wyliczać z trafień i prób, zachowując oryginalnie zgłoszone wartości źródłowe;
- gdy prób jest zero, skuteczność jest nieokreślona / brak mierzalnej próby, a nie 0%;
- zachować dane obu drużyn, jeśli tabela je zawiera.

Dopasowanie zawodnika:
- imię i nazwisko jest podstawowym identyfikatorem;
- numer koszulki może być dodatkowym identyfikatorem;
- niepewne dopasowanie wymaga wyboru użytkownika;
- nie przypisywać statystyk do niewłaściwego zawodnika automatycznie.

### 8.4. Rozszerzalność

DALK jest pierwszym adapterem. Późniejsze formaty lig powinny mapować się do tego samego schematu kanonicznego. Nie budować od razu wielu niepotrzebnych parserów.

## 9. Import Shot Chart — zewnętrzne AI + walidacja w EVOLVE

Nie zakładać, że EVOLVE będzie niezawodnie rozpoznawał dowolne zdjęcia Shot Chart. Zatwierdzony przepływ wykorzystuje zewnętrzne AI do wstępnego odczytu i EVOLVE do walidacji, korekty oraz zapisu.

### 9.1. Przepływ

1. Użytkownik wybiera „Importuj Shot Chart”.
2. EVOLVE pokazuje gotowy prompt do skopiowania.
3. Użytkownik otwiera źródłowy serwis ligi, wybiera zawodnika i Shot Chart.
4. Wkleja prompt i zdjęcie do zewnętrznego AI.
5. AI zwraca dane w ustalonym formacie.
6. Użytkownik wkleja odpowiedź do EVOLVE.
7. EVOLVE parsuje i waliduje dane, rysuje wszystkie punkty na boisku i pokazuje niepewności.
8. Użytkownik może poprawić lokalizacje i rezultat każdego rzutu.
9. Dopiero potwierdzenie zapisuje dane.

### 9.2. Kanoniczne zdarzenia rzutowe

Preferować pojedyncze zdarzenia rzutowe, nie tylko agregaty strefowe. Minimalny kontrakt:
- schema: `evolve-shot-chart-v1`;
- source: `game` lub odpowiedni typ treningowy;
- shots: tablica zdarzeń zawierających znormalizowane `x` i `y` (0–1), `result` (`made` / `missed`) oraz `points` (2 lub 3; osobiste wymagają jawnie określonej obsługi).

Przykładowy kształt (wartości wyłącznie ilustracyjne):

```json
{
  "schema": "evolve-shot-chart-v1",
  "source": "game",
  "shots": [
    {"x": 0.72, "y": 0.24, "result": "made", "points": 3},
    {"x": 0.61, "y": 0.39, "result": "missed", "points": 2}
  ]
}
```

Układ współrzędnych musi być jednoznacznie zdefiniowany względem ustalonego widoku boiska. Nie mieszać orientacji boiska ani układu osi między importami.

### 9.3. Walidacja i pochodzenie

- zewnętrzne AI nie jest źródłem prawdy;
- sprawdzać zakres współrzędnych i dozwolone wartości pól;
- pokazywać niepewne lub niekompletne dane;
- jeśli Box Score istnieje, porównać liczbę rozpoznanych rzutów z liczbą prób;
- rozbieżności pokazać użytkownikowi;
- nie zapisywać bez potwierdzenia;
- zachować informację, że dane pochodzą z importu AI i czy użytkownik je skorygował.

EVOLVE sam wylicza strefy, skuteczność, liczbę prób, mapy i trendy z zapisanych zdarzeń. W przyszłości można dodać ręczne zaznaczanie rzutów bezpośrednio na interaktywnym boisku.

## 10. Postępy — centrum analizy koszykarskiej

Postępy mają odpowiadać na pytanie: czy zawodnik faktycznie staje się lepszy i co konkretnie się poprawia?

### 10.1. Podsumowanie
- aktualne oceny umiejętności;
- zmiany w wybranym okresie;
- mocne strony;
- obszary do poprawy;
- rozwój względem poprzednich okresów;
- rekomendowane kierunki treningowe.

### 10.2. Rzuty
- mapa boiska;
- skuteczność za 2 i 3;
- rzuty wolne;
- skuteczność strefowa;
- porównanie treningów i meczów;
- liczba prób;
- trendy w czasie.

### 10.3. Umiejętności
Osobne analizy ball handlingu, wykończenia, podań, decyzji, obrony i pracy nóg.

### 10.4. Przygotowanie fizyczne
Wyskok, zasięg z miejsca i rozbiegu, sprint, zwinność, kondycja oraz zmiany pomiarów w czasie.

### 10.5. Drille
Historia, wyniki i progresja poszczególnych drillów oraz porównanie rozwoju w różnych ćwiczeniach.

### 10.6. Porównanie okresów
Domyślnie użyteczne porównania, np. ostatnie 4 tygodnie vs poprzednie 4 tygodnie. Pokazywać liczebność próby i porównywalność okresów. Przykładowe metryki:
- rzuty wolne;
- rzuty za 3 na treningu;
- rzuty za 3 w meczach;
- ball handling — błędy.

Ważniejszy od samej różnicy procentowej jest wniosek. Jeżeli poprawa treningowa jest wyraźniejsza niż meczowa, EVOLVE powinien zauważyć lukę transferu i ostrożnie zaproponować zmianę warunków drillów.

### 10.7. Jakość i wiarygodność danych

Każdy widok analityczny powinien, gdy ma to znaczenie, pokazywać:
- źródło danych;
- zakres czasu;
- liczbę prób / meczów / sesji;
- typ aktywności;
- ograniczenia i wiarygodność.

Nie mieszać testów, meczów, treningów i aktywności poza planem. Nie prezentować arbitralnych ocen jako obiektywnego faktu.

## 11. Zasada transferu trening–mecz i hierarchia dowodów

EVOLVE powinien analizować trzy poziomy wykonania:
1. drille statyczne / warunki kontrolowane;
2. treningi z ruchem, presją, decyzją lub obrońcą;
3. występy meczowe.

Mecz jest istotnym dowodem przeniesienia umiejętności do rzeczywistej gry, ale nie ma bezwzględnego pierwszeństwa w każdej statystyce. Mecz ma też małą próbę, zmienne minuty, rolę, jakość obrony i kontekst.

Hierarchia źródeł jako zasada interpretacji:
1. mecze — dowód skuteczności w rzeczywistej grze;
2. treningi koszykarskie — dowód rozwoju i jakości wykonania;
3. testy sportowe — obiektywne pomiary określonych zdolności;
4. samoocena — dodatkowy kontekst, nie zamiennik pomiarów.

Ta hierarchia nie oznacza, że pojedynczy mecz jest ważniejszy od dużej, dobrze zebranej próby treningowej. Wnioski muszą brać pod uwagę próbę i warunki.

Przykład: treningowy rzut za trzy 42%, meczowy 21%. Możliwa hipoteza: brak transferu do warunków meczowych. Przed rekomendacją sprawdzić liczbę prób, dystans, rodzaj rzutu, obronę, minuty i warunki. Możliwe drille: catch-and-shoot po ruchu, rzuty po koźle, ograniczenie czasu, aktywny obrońca. Następnie obserwować kolejne występy, zamiast uznawać hipotezę za pewnik.

## 12. Kanoniczna architektura danych i przepływ

Nie tworzyć kilku niezależnych historii koszykarskich. Różne widoki mają czytać wspólne, kanoniczne dane.

Docelowy przepływ logiczny:

```
Profil użytkownika + Profil koszykarski
             |
             v
Kanoniczna historia aktywności
(mecze / treningi / testy / pomiary / aktywności poza planem)
             |
             v
Analiza, statystyki, trendy i jakość danych
             |
             v
Priorytety + plan rozwoju + progresja drillów
             |
             v
Propozycja kolejnego tygodnia
             |
             v
Wykonanie przez moduł Trening
             |
             v
Nowe wyniki wracają do historii i analizy
```

### 12.1. Typy danych muszą być rozróżnialne

Każdy rekord aktywności powinien jednoznacznie wskazywać rodzaj i źródło, np.:
- mecz;
- zaplanowany trening koszykarski;
- trening koszykarski poza planem;
- trening drużynowy;
- test;
- ręczny pomiar.

Mecz nie może być liczony jako drill; test nie może udawać wyniku meczowego; aktywność poza planem nie może oznaczać wykonania planu.

### 12.2. Jedna historia, wyspecjalizowane rekordy

Dążyć do jednej kanonicznej historii aktywności, z wyspecjalizowanymi danymi domenowymi dla Box Score, zdarzeń rzutowych, drillów, testów i pomiarów. Nie wymuszać jednej płaskiej tabeli, jeśli oznaczałoby to utratę semantyki. Ważna jest wspólna tożsamość, czas, użytkownik, typ, źródło i możliwość powiązania z sesją.

Wcześniejsza analiza kodu wykazała, że `TrainingSessionDB` jest powiązany głównie z treningiem siłowym, a `DrillResultDB` i `SportAttemptDB` nie mają pełnego powiązania z sesją. Przyszły logger koszykarski w Treningu powinien korzystać ze wspólnego fundamentu sesji lub równoważnego spójnego mechanizmu. Nie wdrażać pochopnej migracji bez sprawdzenia aktualnego schematu, migracji i zależności.

### 12.3. Pochodzenie i audytowalność

Dla danych importowanych i wyliczanych zachować:
- źródło;
- czas importu / pomiaru;
- oryginalną wartość, jeśli ma to znaczenie;
- znormalizowaną wartość;
- informację o walidacji i korektach użytkownika;
- powiązanie z meczem, treningiem, testem lub planem.

Nie nadpisywać historii pomiarów ani wyników bez śladu. Zapisy i korekty muszą być bezpieczne dla danych użytkownika.

## 13. Stan obecnego rozwiązania — wyłącznie punkt startowy do weryfikacji

Poniższe informacje pochodzą z wcześniejszej analizy statycznej kodu i dokumentacji, nie z aktualnego testu aplikacji. AI programujące musi je zweryfikować w bieżącym repozytorium i działającym UI przed podejmowaniem decyzji implementacyjnych.

Wcześniej zidentyfikowane elementy:
- `UserDB` zawierał pola takie jak `basketball_profile_json`, `basketball_position`, `sport_focus`, `sport_specialization`, `sport_training_days`, `sport_training_schedule_json`;
- istniały modele `SportAttemptDB` i `DrillResultDB`;
- istniały endpointy prób, testów, ocen, wyników drillów, historii i konfiguracji sportowej;
- istniała funkcja `calculate_sport_ratings` w `app/fitness/sport_scoring.py`;
- katalog drillów był osadzony w routingu i zawierał pozycje innych sportów;
- frontend miał widoki Boisko, Drille, Statystyki i Logi;
- istniały sygnały koszykarskie w generatorze planu;
- nie było kompletnego modułu meczów z importerem Box Score, Shot Chart i pełną analizą;
- występowały różne źródła danych (m.in. localStorage i backend), które wymagały uporządkowania;
- istniały ryzyka niespójnego scalania historii, mieszania testów z treningami i pokazywania sukcesu UI mimo nieudanego zapisu backendu;
- brakowało kompletnego powiązania wyników drillów i prób z cyklem życia sesji.

Nie zakładać, że którykolwiek z tych punktów nadal jest aktualny. Nie usuwać istniejących danych ani funkcji tylko dlatego, że dokument opisuje docelową strukturę.

## 14. Docelowe mapowanie obecnych ekranów

Wcześniej zidentyfikowana nawigacja Sport:
- Boisko;
- Drille;
- Statystyki;
- Logi.

Kierunek docelowy:
- Boisko → Przegląd;
- Drille → koszykarska biblioteka drillów;
- Statystyki → główna analiza w Postępach;
- Logi → uporządkowana historia aktywności, bez tworzenia konkurencyjnego loggera; przyszła integracja z Treningiem;
- dodać Plan rozwoju;
- dodać Mecze.

To mapowanie nie oznacza bezrefleksyjnego usuwania istniejących ekranów. Należy zachować przydatne funkcje, dane i przepływy oraz przenieść je do właściwych miejsc.

## 15. Rekomendowana kolejność wdrażania

Cały docelowy model należy zaprojektować spójnie od początku, ale wdrażać w kolejności, w której kolejne funkcje mają wiarygodne dane wejściowe.

1. **Fundament Sport i profil zawodnika**
   - kanoniczny profil koszykarski;
   - historia i pomiary;
   - źródła danych, typy aktywności i identyfikacja zawodnika;
   - uporządkowanie istniejących danych bez utraty historii.

2. **Mecze i import Box Score**
   - terminarz i historia spotkań;
   - dodawanie meczu;
   - deterministyczny importer DALK;
   - walidacja, korekta, podgląd i potwierdzenie;
   - szczegóły meczu i Box Score.

3. **Shot Chart i analiza rzutów**
   - kontrakt danych;
   - gotowy prompt do zewnętrznego AI;
   - import, walidacja, korekta punktów i interaktywna mapa;
   - porównanie z Box Score.

4. **Profesjonalna biblioteka drillów**
   - kanoniczne ID i metadane;
   - kategorie i progresywne warianty;
   - szczegóły drillów;
   - logowanie wyników poza planem;
   - historia drillów.

5. **Postępy koszykarskie**
   - sześć obszarów analizy;
   - wiarygodność i kalibracja ocen;
   - porównanie treningów z meczami;
   - rekomendacje oparte na danych.

6. **Generator planu rozwoju**
   - cykl 4–8 tygodni;
   - automatyczne priorytety z uzasadnieniem;
   - szczegółowy tydzień;
   - adaptacja tygodniowa;
   - progresja drillów z zatwierdzeniem użytkownika;
   - uwzględnianie meczów, drużynowych treningów, dostępności i regeneracji.

Generator można projektować równolegle na poziomie kontraktów i architektury, ale pełną adaptację wdrażać po zbudowaniu wiarygodnych źródeł: meczów, drillów i historii.

## 16. Zasady pracy AI programującego i weryfikacji produktu

AI programujące ma dostęp do fizycznie działającej strony EVOLVE i może ją otwierać, przeklikiwać oraz sprawdzać zachowanie UI. Należy aktywnie korzystać z tej możliwości.

### 16.1. Gdy stan UI lub zachowanie jest niejasne

Nie zgadywać na podstawie samego kodu ani dawnych screenshotów. Zlecić AI programującemu:
- uruchomienie/otwarcie właściwej wersji aplikacji;
- przejście rzeczywistego przepływu użytkownika;
- sprawdzenie widoków, stanów pustych, błędów, formularzy i nawigacji;
- obserwację żądań sieciowych i odpowiedzi API, jeśli pomaga to zdiagnozować problem;
- raport z konkretnymi obserwacjami, screenshotami i krokami odtworzenia.

Discovery w przeglądarce ma poprzedzać decyzje o przebudowie niejasnego UI. Nie wykonywać dużego audytu bez konkretnego celu.

### 16.2. Weryfikacja implementacji

Weryfikować rzeczywiste przepływy użytkownika, nie tylko istnienie endpointów lub komponentów. Dla istotnych funkcji sprawdzać:
- poprawność wyświetlania danych;
- zapis i ponowne odczytanie z backendu;
- obsługę błędów i stanów ładowania;
- zachowanie danych po odświeżeniu;
- walidację i przypadki brzegowe;
- brak podwójnego liczenia;
- brak utraty istniejących danych;
- spójność między widokami.

W przypadku importów wymagany jest podgląd przed zapisem i testy danych niepoprawnych/niejednoznacznych. W przypadku planu wymagany jest podgląd zmian i świadome zatwierdzenie.

### 16.3. Bezpieczeństwo zmian w repozytorium

Przed pracą sprawdzić lokalny `main`, `origin/main`, SHA i working tree. Chronić wszystkie niezacommitowane zmiany użytkownika. Nie wykonywać resetów, force-push, czyszczenia ani nadpisywania plików użytkownika. Nie commitować przypadkowych artefaktów lub danych testowych użytkownika.

## 17. Kryteria jakości produktu

Moduł będzie uznawany za dobrze zrealizowany, gdy:
- użytkownik może uzupełniać profil stopniowo;
- pomiary zachowują historię;
- mecze można dodawać i później odtwarzać w pełnych szczegółach;
- Box Score importuje się deterministycznie, z walidacją i podglądem;
- Shot Chart można zweryfikować i poprawić przed zapisem;
- katalog drillów ma stabilne identyfikatory, sensowne metryki i progresję;
- aktywności poza planem aktualizują analizę, ale nie fałszują realizacji planu;
- Postępy rozróżniają źródła, próbę i wiarygodność;
- analiza trening–mecz nie wyciąga pochopnych wniosków;
- plan 4–8 tygodni adaptuje się na podstawie rzeczywistych danych, a nie losowej regeneracji;
- użytkownik zatwierdza ważne zmiany i progresję;
- Sport, Postępy, Profil i Trening mają jasne, niepowielające się odpowiedzialności;
- całość działa w rzeczywistym UI, a nie tylko w testach jednostkowych.

## 18. Dokumenty powiązane i utrzymanie specyfikacji

Dokument należy czytać razem z:
- [EVOLVE_PRODUCT_VISION.md](EVOLVE_PRODUCT_VISION.md) — nadrzędna wizja produktu;
- [EVOLVE_CURRENT_STATE.md](EVOLVE_CURRENT_STATE.md) — aktualny stan repozytorium (wymaga bieżącej aktualizacji);
- [EVOLVE_PLAN_MODULE_SPEC.md](EVOLVE_PLAN_MODULE_SPEC.md) — specyfikacja modułu planu siłowego.

Zasady utrzymania:
- ten dokument jest źródłem zaakceptowanych wymagań produktu Sport i powiązanych obszarów;
- dokumentacja stanu repo opisuje implementację, a nie zmienia po cichu zamysłu produktu;
- jeśli implementacja wymaga zmiany produktu, najpierw opisać konflikt i zaproponować decyzję;
- po wdrożeniu większego etapu zaktualizować dokumentację stanu i status realizacji, nie przepisywać całej specyfikacji;
- każdą zmianę specyfikacji oznaczać jako świadomą decyzję lub zweryfikowane doprecyzowanie.

---

**Ostateczny kierunek:** EVOLVE ma znać profil zawodnika, oceniać jego rzeczywiste umiejętności, analizować występy meczowe, rozumieć różnice między treningiem a meczem, dobierać profesjonalne drille, stopniowo rozwijać ich trudność, tworzyć plan na kilka tygodni, adaptować go na podstawie rzeczywistych wyników i pokazywać, czy zawodnik faktycznie robi postępy.


## 19. Doprecyzowanie decyzji produktowych — 2026-12-26

Użytkownik zaakceptował i doprecyzował kierunek Sport. Szczegółowy, aktualny zapis decyzji znajduje się w [EVOLVE_SPORT_PRODUCT_DECISIONS_2026-12-26.md](EVOLVE_SPORT_PRODUCT_DECISIONS_2026-12-26.md) i stanowi uzupełnienie tej specyfikacji. W szczególności:

- Docelowa nawigacja pozostaje: Przegląd, Plan rozwoju, Drille, Mecze; Postępy, Profil i Trening pozostają odrębnymi głównymi obszarami z jasno rozdzielonymi odpowiedzialnościami.
- Trening jest wspólnym miejscem wykonywania sesji siłowych i koszykarskich. Sport planuje i analizuje, ale nie tworzy drugiego loggera ani konkurencyjnego kalendarza.
- Kreator planu ma automatycznie wykorzystywać znane dane, prowadzić użytkownika do uzupełnienia braków i pytać tylko o informacje potrzebne do wartościowego planu.
- System sam dobiera wielotygodniowy horyzont (zwykle około 6 tygodni, docelowo 4–8), a szczegółowy tydzień adaptuje na podstawie wyników, meczów, obciążenia i regeneracji.
- Dostępność rozróżnia indywidualny trening na boisku, trening drużynowy, krótki czas indywidualny przed/po treningu oraz grę 5 na 5. EVOLVE nie narzuca drillów podczas aktywności prowadzonych przez trenera; może proponować intencje obserwacyjne, a statystyki z gry pozostają opcjonalne.
- 61 istniejących drillów to dobry punkt startowy. Priorytetem są jakość instrukcji, stabilne ID, odpowiednie metryki i niezawodne logowanie; materiały wideo są późniejszym rozszerzeniem.
- Na liście rozegranych meczów należy zapewnić akcję podglądu szczegółów meczu, obok edycji.
- Shot Chart pozostaje ostatnim dużym etapem rozwoju Sport i planowania koszykarskiego.
- EVOLVE ma jawnie odmawiać oceny przy niewystarczających lub sprzecznych danych, podając powód i następny krok.
- Priorytetem są duże, użyteczne etapy i widoczny postęp; nie należy zapętlać się w mikroaudytach, szerokim sprzątaniu niezwiązanych testów ani refaktorach bez wartości dla użytkownika.

W razie rozbieżności szczegółowy dokument decyzji z 2026-12-26 doprecyzowuje wcześniejszy zamysł; nie oznacza automatycznie, że opisane funkcje są już zaimplementowane.
