# EVOLVE Sport — decyzje produktowe i doprecyzowanie kierunku

> **Data:** 2026-12-26  
> **Status:** zaakceptowane decyzje produktowe użytkownika; obowiązują łącznie z `EVOLVE_SPORT_MODULE_SPEC.md`.  
> **Cel:** doprecyzować UX i zachowanie Sport na podstawie przeglądu działającej aplikacji. To specyfikacja produktu, nie opis tego, co już zaimplementowano.

## 1. Decyzje nadrzędne

- Zachować koszykówkę jako jedyny aktualny sport.
- Zachować odpowiedzialności: **Sport planuje i analizuje rozwój; Trening prowadzi wykonanie i zapis; Postępy analizują wyniki; Profil przechowuje kanoniczne dane zawodnika**.
- Nie tworzyć równoległego kalendarza, loggera ani drugiego profilu koszykarskiego.
- Najpierw doprowadzić do działania logikę, przepływy danych i kompletne funkcje. Wizualne dopracowanie ekranów wykonać po stabilizacji funkcjonalnej, jako osobny, ograniczony etap.
- Każdy etap ma przynosić widoczny postęp. Unikać mikroetapów, powtarzanych audytów, refaktorów bez wartości dla użytkownika i rozbudowy infrastruktury dla samej infrastruktury.
- Rdzeń ma działać deterministycznie; brak danych nie może być zastępowany zgadywaniem ani pozornie precyzyjną oceną.

## 2. Nawigacja i odpowiedzialności

Docelowe podzakładki Sport:
1. **Przegląd** — obecny ekran „Boisko” rozwijany w czytelne centrum zawodnika.
2. **Plan rozwoju** — konfiguracja, generowanie i adaptacja indywidualnego planu koszykarskiego.
3. **Drille** — biblioteka, szczegóły, warianty i aktywności poza planem.
4. **Mecze** — terminarz, historia, szczegóły spotkań, Box Score i analiza.

„Statystyki” pozostają w głównej zakładce **Postępy**. Profil koszykarski jest edytowany w głównej zakładce **Profil**. Sport nie powinien powielać tych samych pól ani obliczeń.

Główna zakładka **Trening** jest wspólnym miejscem wykonywania zaplanowanych sesji siłowych i koszykarskich. Powinna prezentować spójny harmonogram tygodnia i uruchamiać właściwy, wyspecjalizowany tryb sesji. Sport może tworzyć koszykarskie pozycje planu, ale nie może implementować konkurencyjnego loggera.

## 3. Przegląd zawodnika

Obecny ekran „Boisko” zawiera m.in. kartę zawodnika, najbliższy krok/test, ocenę ogólną, sumę rzutów, skuteczność, aktywność, mocne strony i priorytety, cel aktywny, ostatnie mecze oraz ostatnią aktywność/drille.

Zachować wartościowe informacje i akcje, ale uporządkować hierarchię:
- kim jest zawodnik i jaki jest stan kompletności profilu;
- aktualny status rozwoju i wiarygodne mocne strony/obszary do poprawy;
- najważniejszy następny krok;
- aktywny cel i postęp;
- ostatnie mecze oraz aktywności;
- czytelne wezwania do uzupełnienia brakujących danych.

Nie eksponować pustych ani niewiarygodnych ocen jako faktów. Jeśli danych brakuje, pokazać czego brakuje i dlaczego. Szczegółowe odświeżenie wizualne wykonać po domknięciu logiki.

## 4. Plan rozwoju — konfiguracja i inteligencja

Plan rozwoju jest kluczową funkcją Sport. Przed generowaniem pokaż przejrzysty, estetyczny i funkcjonalny kreator. Ma on:
- automatycznie uzupełniać dane znane z Profilu, historii, meczów i Treningu;
- pytać tylko o informacje rzeczywiście potrzebne do wartościowego i bezpiecznego planu;
- wskazywać brakujące dane, wyjaśniać ich znaczenie i prowadzić do właściwego miejsca ich uzupełnienia;
- rozróżniać dane wymagane, opcjonalne i nieznane;
- umożliwiać sprawdzenie podsumowania wejść i priorytetów przed wygenerowaniem planu.

Silnik ma rozumieć kontekst zawodnika: pozycję i rolę (np. PG), doświadczenie, mocne/słabe strony, cele, dostępny sprzęt i miejsce, czas, obciążenie, treningi drużynowe, mecze, regenerację, wyniki drillów i dane meczowe. Nie wolno traktować wszystkich pozycji ani zawodników identycznie.

### Horyzont i adaptacja
- Użytkownik nie wybiera ręcznie długości cyklu w podstawowym kreatorze.
- System sam dobiera sensowny horyzont wielotygodniowy, zwykle około 6 tygodni, w granicach docelowych 4–8 tygodni, biorąc pod uwagę kalendarz, sezon, dane i cele.
- Początkowy plan ma zawierać dalszą strukturę cyklu, ale szczegółowy plan tygodnia jest aktualizowany co tydzień na podstawie nowych dowodów.
- Adaptacja ma zachowywać elementy działające i zmieniać tylko to, co wymaga zmiany. Nie regenerować całego planu bez powodu.
- Ważne zmiany i progresja drillów są przedstawiane z uzasadnieniem i wymagają zatwierdzenia użytkownika.
- Każda decyzja ma być wyjaśnialna, odtwarzalna i audytowalna.

### Transfer trening–mecz
Wyniki meczowe są kluczowym dowodem tego, czy umiejętność przekłada się na grę. System ma porównywać trening i mecze, ale uwzględniać typ próby, liczbę prób, kontekst, minuty, rolę, presję/obronę tylko jeśli dane na to pozwalają oraz poziom pewności. Przykład: dobry rzut treningowy i słaby meczowy ma uruchomić ostrożną analizę możliwej luki transferu, nie automatyczną diagnozę presji. Pozycja PG powinna wpływać na priorytety (np. prowadzenie gry, decyzje i podania), ale nie może prowadzić do stereotypowego lub sztywnego planu.

## 5. Dostępność, treningi drużynowe i 5 na 5

Kreator planu powinien zbierać tygodniową dostępność: dni, możliwy czas, miejsce/warunki (np. hala, boisko, dom) i ograniczenia.

Dla każdego dnia użytkownik może określić rodzaj aktywności:
- **indywidualny czas na boisku/hali** — EVOLVE może przypisać konkretne drille i sesję do wykonania;
- **trening drużynowy** — aktywność prowadzona przez trenera, której EVOLVE nie próbuje zastępować własnym zestawem drillów;
- **czas przed/po treningu drużynowym** — np. 15 minut dostępnego czasu; EVOLVE może zaproponować krótki, adekwatny blok indywidualny;
- **gra 5 na 5 / sparing** — EVOLVE może podać 1–3 konkretne intencje obserwacyjne (np. szukanie określonych sytuacji rzutowych, decyzje pick-and-roll), a statystyki/notatki po grze są opcjonalne;
- **mecz** — uwzględniany w obciążeniu i priorytetach tygodnia.

Trening drużynowy i 5 na 5 muszą być uwzględniane w obciążeniu i harmonogramie, ale nie wolno zakładać, że użytkownik może dowolnie realizować na nich drille z planu. Statystyki z gry mogą być niekompletne; brak opcjonalnych logów nie może blokować realizacji planu ani być traktowany jako zerowy wynik.

## 6. Drille i logowanie

Obecne 61 drillów to dobry punkt startowy; katalog można rozszerzać później. Priorytetem jest jakość, nie sama liczba.

Każdy drill powinien mieć stabilne kanoniczne ID, jasną instrukcję, cel, poziom/warianty, wymagania sprzętowe i przestrzenne, parametry wykonania, właściwy typ wyniku, kryteria jakości/progresji oraz — jeśli dostępne — źródło/referencję. Nie narzucać wszystkim drillom metryki trafienia/próby.

Logowanie musi zapisywać poprawne, typowane wyniki i kontekst wykonania, być odporne na błędy/ponowienia i nie pokazywać sukcesu UI, jeśli zapis backendowy się nie powiódł. Planowane i rzeczywiście wykonane dane pozostają rozróżnione. Szczegóły techniczne integracji mają być oparte na aktualnych modelach i przepływach Treningu; nie dodawać nowego loggera bez wykazania, że istniejący nie może obsłużyć wymagań.

Materiały wideo (np. starannie dobrane krótkie demonstracje YouTube) są wartościowym rozszerzeniem, ale późniejszym — po jakości katalogu, instrukcji i logowania.

## 7. Mecze

Zachować istniejące tworzenie meczów, terminarz, Box Score i importer DALK, jeśli testy i rzeczywiste przepływy potwierdzają poprawność.

Dodać możliwość otwarcia **podglądu/szczegółów rozegranego meczu** z listy (np. akcja „Podgląd” obok „Edytuj”). Szczegóły powinny docelowo zawierać podsumowanie, Box Score, analizę i — w późniejszym etapie — Shot Chart. Nie zastępować istniejącego edytora.

Dopracowanie wizualne terminarza, formularza dodawania meczu i importera wykonać po zapewnieniu prawidłowych przepływów, walidacji i zapisu. Automatyczne raporty meczowe, bardziej rozbudowana analiza rywala, porównania wcześniejszych występów i metryki taktyczne są zaakceptowanymi rozszerzeniami, ale powinny bazować na dostępnych, wiarygodnych danych.

## 8. Shot Chart i późniejsze rozszerzenia

Shot Chart jest zaakceptowany, ale ma być **ostatnim dużym etapem** rozwoju modułu Sport i planowania koszykarskiego. Wykorzystać istniejący dokument/specyfikację importu przez ustrukturyzowany wynik zewnętrznego AI, korektę i jawne potwierdzenie użytkownika. Nie implementować go kosztem domknięcia podstawowego cyklu Sport → Trening → Historia → Postępy → Adaptacja.

Poza Shot Chart, materiały wideo, automatyczne raporty, analiza rywala, porównania występów i metryki taktyczne pozostają w dalszej kolejności. Nie usuwać ich z wizji, ale nie pozwolić im blokować podstawowego produktu.

## 9. Oceny, braki danych i zaufanie

EVOLVE może odmówić wystawienia oceny lub rekomendacji, jeśli dane są niewystarczające, sprzeczne, nieaktualne albo mają zbyt małą próbę. Musi wtedy:
- jasno powiedzieć, czego nie może wiarygodnie ocenić;
- podać powód i poziom pewności;
- wskazać najprostszy wartościowy następny krok (test, log, uzupełnienie profilu lub kolejny mecz);
- nie przedstawiać braku danych jako zera;
- nie ukrywać niepewności pod pozornie precyzyjną punktacją.

Wyniki z meczów, treningów, testów i samooceny muszą pozostać odrębnymi źródłami. Adaptacja powinna korzystać z trendów i odpowiedniej liczebności próby, nie pojedynczych obserwacji.

## 10. Kolejność rozwoju — decyzja wykonawcza

Kolejność ma być pragmatyczna, z dużymi, wartościowymi etapami i bez zapętlania:

1. **Synchronizacja i bezpieczny punkt startowy** — ustalić lokalny stan, branch, SHA i working tree; zachować niezacommitowane zmiany. Zidentyfikować aktualne testy/CI istotne dla Sport. Nie rozpoczynać szerokiego sprzątania wszystkich historycznych błędów CI.
2. **Domknięcie podstawowego przepływu Sport** — wykorzystać istniejące API i dane; zapewnić spójny Przegląd, działające Drille i Mecze, szczegóły meczu oraz brakujące połączenia. Każdy etap ma mieć testy i widoczny rezultat.
3. **Wspólny przepływ Sport → Trening → Historia → Postępy** — sesje siłowe i koszykarskie w jednym harmonogramie Treningu, właściwe tryby wykonania i wiarygodne zapisy koszykarskie.
4. **Wiarygodna analityka** — ujednolicić definicje/oceny, źródła, próbę i pewność; naprawić błędy mapowania danych w UI.
5. **Generator i adaptacja planu rozwoju** — dopiero na wiarygodnych danych zbudować kreator, priorytety, wielotygodniowy plan, planowanie dostępności/drużynowych aktywności i cotygodniową adaptację.
6. **Ostatni etap: Shot Chart** — zgodnie z osobną specyfikacją, wraz z walidacją i korektą danych.
7. **Polish UX i dalsze rozszerzenia** — po logice: dopracowanie wizualne Przeglądu, Meczy, kreatora i pozostałych ekranów; następnie media drillów, raporty i rozszerzona analiza.

Kolejność można zmienić, jeśli aktualny kod wykaże, że zależność jest już rozwiązana lub inna kolejność dostarczy szybciej kompletną wartość. Nie wolno jednak pomijać integralności danych, bezpieczeństwa, testów krytycznych przepływów ani ochrony niezacommitowanych zmian.

## 11. Zasady współpracy i raportowania

- Przed każdą implementacją ustalić branch i bazowy SHA; utworzyć osobny branch zadania i wyraźny checkpoint Git (najlepiej pusty commit), nie commitując cudzych zmian.
- Przed synchronizacją sprawdzić `git status`, lokalne commity i różnice względem GitHub. Nie używać destrukcyjnego resetu, force-push ani czyszczenia working tree.
- AI programujące ma przedstawić krótki plan zakresu, następnie implementować bez zbędnych rund audytu.
- Używać testów adekwatnych do zmiany; browser/UI inspection ograniczać do istotnych zmian interfejsu i końcowej weryfikacji przepływu.
- Nie naprawiać niezwiązanych historycznych testów ani nie wykonywać szerokich refaktorów bez konkretnej potrzeby.
- Raport końcowy ma być krótki: rezultat użytkowy, zmienione obszary, testy, ewentualne znane ograniczenia oraz bazowy i końcowy SHA.
- Jeśli zadanie nie wymaga długiego wyjaśnienia, komunikaty mają być krótkie, oszczędne tokenowo.

## 12. Definicja ukończenia

Moduł Sport jest gotowy, gdy użytkownik może:
- zobaczyć zrozumiały i wiarygodny przegląd zawodnika;
- uzupełnić brakujące dane w odpowiednich miejscach;
- otrzymać profesjonalny, kontekstowy plan koszykarski;
- uwzględnić dostępność, treningi drużynowe, krótkie okna indywidualne, 5 na 5 i mecze;
- wykonać sesje koszykarskie w głównym Treningu;
- zapisać poprawne wyniki drillów i aktywności;
- dodawać mecze, importować Box Score i przeglądać szczegóły spotkań;
- zobaczyć Postępy oparte na prawidłowych, rozróżnionych źródłach;
- otrzymywać ostrożną, uzasadnioną adaptację planu co tydzień;
- rozumieć, kiedy EVOLVE nie ma wystarczających danych do oceny.

Wszystko to musi działać end-to-end w aplikacji, nie tylko istnieć w API lub testach jednostkowych.
