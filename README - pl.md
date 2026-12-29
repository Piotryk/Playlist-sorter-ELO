# Playlist ELO sorter

[English version](README.md)

Playlist ELO sorter pomaga posortować playlisty na Spotify po ulubionych utworach, porównując piosenki parami. Wybierasz utwór, który bardziej lubisz, a aplikacja aktualizuje lokalne ratingi ELO. Gdy kolejność topki jest gotowa, możesz zapisać ją z powrotem na Spotify. Postęp jest zapisywany lokalnie, więc możesz zamknąć apliakcję i wrócić do niej później.

## Wymagania

- Windows i Python 3.11 (projekt korzysta z `.venv`).
- Do odtwarzania potrzebne jest konto Spotify Premium oraz otwarta aplikacja Spotify na telefonie lub komputerze. Porównywanie, ranking, reset i publikacja działają bez Premium; publikacja wymaga konta z uprawnieniami do modyfikowania playlisty.
- Dostęp do Spotify API [Spotify Developer Dashboard](https://developer.spotify.com/dashboard).

## Konfiguracja

1. Skopiuj `.env.example` do `.env` i uzupełnij `SPOTIPY_CLIENT_ID`, `SPOTIPY_CLIENT_SECRET` oraz `SPOTIPY_CLIENT_URL` (Redirect URIs).
2. `SCOPE_MASTER` w `.env` musi zawierać:
   `playlist-read-private playlist-read-collaborative playlist-modify-public playlist-modify-private user-read-private user-read-playback-state user-modify-playback-state`.
3. Po zmianie zakresu uprawnień usuń plik `data/oauth_cache` i zaloguj się ponownie przy następnym starcie (Spotify otworzy przeglądarkę).

Ustawienia, historia porównań, kopie zapasowe i okładki są przechowywane lokalnie w katalogu `data/`. Plik `.env` nie jest częścią repozytorium.
Jeśli chceszzmienić jakieś paramatry (np. parametry używane do liczenia ELO) to znajdują się wszyskie w `src/defaults.py`

## Język i kopiowanie tekstu

- Aplikacja domyślnie uruchamia się po angielsku. Przełącznik **EN | PL** na ekranie wyboru playlisty i w widoku sortowania zmienia język; wybór jest zapamiętywany.
- Obok przełącznika **EN | PL** w obu widokach znajduje się checkbox **Tooltipy** (domyślnie zaznaczony). Odznaczenie wyłącza wyłącznie dymki pokazywane po najechaniu myszą — klikalne **?** nadal otwierają swoje opisy. Ustawienie jest wspólne dla obu widoków i zapamiętywane między uruchomieniami.

## Logo i link do Spotify

W obu głównych widokach (wybór playlisty i sortowanie) znajduje się białe pełne logo Spotify (wersja monochromatyczna na ciemnym tle) oraz klikalny link **OPEN SPOTIFY** — gdy aplikacja Spotify jest zainstalowana na komputerze — albo **GET SPOTIFY FREE**, gdy jej nie ma. W widoku wyboru playlisty znajduje się w nagłówku tuż obok tekstu **Twoje playlisty**, a w widoku sortowania — w stopce panelu rankingu:

- w widoku sortowania link otwiera bieżącą playlistę w aplikacji Spotify (`spotify:playlist:<id>`), a gdy aplikacji nie ma lub nie da się jej uruchomić — w przeglądarce (`https://open.spotify.com/playlist/<id>`);
- w widoku wyboru playlisty link otwiera aplikację Spotify, a gdy jej nie ma lub nie da się jej uruchomić — stronę `https://open.spotify.com/`.

Nazwa aplikacji to **Playlist ELO sorter**, a jej własna ikona (wariant z nutą i strzałkami) jest widoczna tylko na pasku tytułu okna i na pasku zadań Windows.

## Jak używać

### 1. Wybierz playlistę

Przy pierwszym uruchomieniu Spotify otworzy przeglądarkę w celu autoryzacji.

Po starcie zobaczysz listę swoich playlist (prywatnych i współdzielonych). Ostatnio wybrana playlista jest podświetlona. Kliknij **Odśwież**, aby ponownie pobrać listę, albo **Wybierz** na wybranej playliście, aby przejść do sortowania.

Nad listą, w jednej poziomej linii, znajdują się checkboxy (każdy z klikalnym **?** i krótkim opisem opcji):

- **Wstępnie posortowana** — jeśli playlista nie ma jeszcze historii porównań, zaznaczenie nadaje utworom początkowe ratingi zgodnie z ich kolejnością na playliście. Jeśli playlista ma już historię porównań, ustawienie jest ignorowane i używane są zapisane ratingi. Tryb jest pamiętany dla każdej playlisty; po resecie ratingów zostanie zastosowany ponownie.
- **Duplikaty na podstawie nazw** (domyślnie zaznaczony) — utwory o różnych identyfikatorach Spotify, ale tym samym tytule, wykonawcach i czasie trwania są traktowane jako jeden utwór (wspólne ELO, dodatkowe wystąpienia trafiają na koniec playlisty podczas aktualizacji). Odznaczenie grupuje utwory wyłącznie po identyfikatorze.
- **Usuń brakujące utwory z bazy** (domyślnie odznaczony) — przy wczytaniu playlisty trwale usuwa z lokalnej bazy utwory, których nie ma już na playliście Spotify, razem z ich ratingiem i historią porównań. Nie dotyczy innych playlist. Po odznaczeniu brakujące utwory są tylko dezaktywowane, a ich historia zostaje zachowana.
- Stan tych opcji jest pamiętany tylko do zamknięcia aplikacji (przy automatycznym otwarciu playlisty duplikaty po nazwach są włączone, a usuwanie brakujących wyłączone).

Checkboxy opcji są ułożone w jednej poziomej linii, a po prawej stronie tego wiersza (nad cienkim separatorem i siatką kart) znajduje się pole **Szukaj w playlistach**. Wpisz fragment nazwy playlisty (bez względu na wielkość liter i z polskimi znakami) i naciśnij `Enter`: pierwsza pasująca playlista zostanie lekko podświetlona (jej ramka zaznaczenia pozostaje bez zmian), a lista przewinięta tak, by karta była widoczna (pośrodku, a przy górze/dole — w widocznym obszarze). Kolejny `Enter` przechodzi do następnego trafienia, a po ostatnim wraca do pierwszego. `Shift+Enter` szuka w drugą stronę: bez aktywnego trafienia wybiera ostatnią pasującą playlistę, a kolejne naciśnięcia przechodzą wstecz (po pierwszym wracają do ostatniego). Zmiana tekstu czyści aktywne podświetlenie, a karty nie są ukrywane. `Esc` lub kliknięcie poza polem zdejmuje fokus z pola (pusty tekst odzyskuje placeholder, a wpisany tekst zostaje), `Ctrl+Backspace` usuwa całe słowo na lewo od kursora, a `Ctrl+Delete` całe słowo na prawo (wraz z następującymi spacjami); przy zaznaczeniu skrót usuwa zaznaczenie. Jeśli po naciśnięciu `Enter` nie ma żadnego trafienia, ramka pola zmienia kolor z zielonej na czerwoną i wraca do zielonej po zmianie tekstu, wyczyszczeniu pola lub znalezieniu trafienia. Po najechaniu myszą na pole (gdy nie jest aktywne) pojawia się dymek z podpowiedzią `Enter — następne trafienie · Shift+Enter — poprzednie`; przycisk **Odśwież** nie ma dymka.

### 2. Porównuj utwory

Na ekranie sortowania widzisz dwie karty utworów. Wybierz ten, który bardziej lubisz, przyciskiem **Wybieram** albo klawiszem `←` / `→`. Jeśli utwory są równie dobre, kliknij **Remis** albo naciśnij `↓`. Remis zmienia rating mocniej niż zwykłe porównanie (podwójny współczynnik K), a gdy oceny różnią się o co najmniej 2 punkty (licząc z zaokrąglonych wartości widocznych w rankingu), każda strona zmienia się o co najmniej 1 punkt — faworyt traci, a słabszy zyskuje. Remis utworów z równym ratingiem nie zmienia ocen.

- Po każdym wyborze kolejna para pojawia się automatycznie.
- **Cofnij** (przycisk na dole kolumny między kartami, pod **Remis**, lub `Ctrl+Z`) cofa ostatnie porównanie bieżącej playlisty: przywraca ELO, liczbę gier, zwycięstwa i porażki oraz pokazuje ponownie poprzednią parę. Działa tylko wtedy, gdy porównanie należy do bieżącej playlisty, zostało wykonane w ciągu ostatnich 10 minut (`UNDO_WINDOW_MINUTES` w `src/defaults.py`) i oba utwory są nadal na playliście (także przez aliasy po relinkowaniu). Można cofać kolejne porównania, dopóki spełniają te warunki. Oznaczenia **Zaznacz do usunięcia** nie są przy tym zmieniane. Po nieudanej próbie pojawia się komunikat, a przycisk i skrót są nieaktywne do następnego głosu. Udane cofnięcie odblokowuje publikację na Spotify; na czas publikacji przycisk **Cofnij** jest nieaktywny. Mini-turniej źle znosi cofanie — licznik gier zmniejsza się o 1, ale kolejne pary mogą się różnić od pierwotnego przebiegu.
- Na każdej karcie pod czasem trwania widać obecne ELO i liczbę gier w formacie `1500 (5)` — tak samo jak w rankingu.
- **Dobór par** oferuje: **Mini-turniej (domyślny)** — wybiera mniejsze grupy utworów z najmniejszą liczbą gier i rozgrywa w nich pary według harmonogramu round-robin (metoda kołowa), żeby najpierw pokryć wszystkie unikalne pary; jeśli turniej ma więcej gier niż unikalnych par, gra dalej w tym samym składzie z powtórzeniami; **Nowe utwory** — wybiera jeden utwór z najmniejszą liczbą gier i losowego przeciwnika spośród pozostałych (nowy utwór może być porównywany wielokrotnie, dopóki ma najmniej gier); **Najmniej gier** — wybiera parę o najmniejszej łącznej liczbie gier (utwór z mniejszą liczbą gier zawsze trafia do pary przed dwoma utworami z większą liczbą gier), potem preferuje pary grane rzadziej i najbliższe ratingiem; **Losowy** — wybiera pary przypadkowo; **Zachowaj jedno** — zostawia jeden utwór z poprzedniej pary i dobiera mu kolejnego przeciwnika. Dodatkowo dostępnych jest sześć trybów **Focus**: **Focus top**, **Focus bottom** i **Focus middle** preferują odpowiednio górę, dół lub środek rankingu (domyślnie 1/5 listy odpowiada za 80% ważonych wyborów, każdy utwór ma niezerową szansę). Każdy z nich ma dwa warianty: **oba z rozkładu** (oba utwory pary losowane z rozkładu) oraz **jeden + losowy** (jeden utwór z rozkładu, drugi losowo spośród pozostałych).
- Pasek postępu pokazuje, ile utworów ma już minimalną liczbę porównań (domyślnie 5) do osiągnięcia sensownych wyników. Po osiągnięciu progu pojawia się status **Gotowe do sortowania** — nadal możesz porównywać dalej, aby doprecyzować wyniki. Procent postępu uwzględnia każdy aktywny utwór do progu (nadwyżka ponad próg nie zwiększa procentu; duplikaty i utwory spoza playlisty nie są liczone). Procent jest zaokrąglany w dół, więc `100%` pojawia się dopiero po osiągnięciu progu przez wszystkie utwory. W wierszu statystyk, obok aktywnych utworów i plików lokalnych, pokazywana jest też liczba utworów nieaktywnych — bez dostępnego odtwarzania (klasyczne pliki lokalne, utwory bez URI oraz niedostępne w Twoim rynku Spotify).
- Po lewej stronie znajduje się panel **Ranking ELO** z aktualną kolejnością, która zostanie zapisana na Spotify. Panel służy tylko do podglądu. Kolory oznaczają: zielony — zwycięzca ostatniego porównania, czerwony — przegrany, żółty — utwór bez porównań, neutralny — pozostałe.
- W nagłówku panelu rankingu, obok napisu **Ranking ELO**, znajduje się pole **Szukaj w utworach**. Wpisz fragment wykonawcy lub tytułu (bez względu na wielkość liter i z polskimi znakami; np. `enemy war` pasuje do `Arch Enemy - War Eternal`) i naciśnij `Enter`: pierwsze trafienie zostanie lekko podświetlone, a lista przewinięta tak, by było widoczne (pośrodku, a przy górze/dole — w widocznym obszarze). Kolejny `Enter` przechodzi do następnego trafienia, a po ostatnim wraca do pierwszego. `Shift+Enter` szuka w drugą stronę: bez aktywnego trafienia wybiera ostatnie pasujące trafienie, a kolejne naciśnięcia przechodzą wstecz (po pierwszym wracają do ostatniego). Zmiana tekstu czyści aktywne podświetlenie. Gdy kursor jest w polu wyszukiwania, strzałki `←`/`→`/`↓`/`↑` oraz skróty playbacku służą do edycji tekstu i nie wywołują głosowania, remisu, pauzy ani odtwarzania; `Esc` lub kliknięcie poza polem zdejmuje fokus z pola i przywraca skróty (pusty tekst odzyskuje placeholder, a wpisany tekst zostaje). W polu działają też standardowe skróty: `Ctrl+Backspace` usuwa całe słowo na lewo od kursora, a `Ctrl+Delete` całe słowo na prawo (wraz z następującymi spacjami); gdy fragment tekstu jest zaznaczony, skrót usuwa zaznaczenie. Jeśli po naciśnięciu `Enter` nie ma żadnego trafienia, ramka pola zmienia kolor z zielonej na czerwoną; wraca do zielonej po zmianie tekstu, wyczyszczeniu pola lub znalezieniu trafienia. Po najechaniu myszą na pole (gdy nie jest aktywne) pojawia się dymek z podpowiedzią `Enter — następne trafienie · Shift+Enter — poprzednie`.
- Panel rankingu dopasowuje szerokość do okna: przy domyślnym rozmiarze pozostaje bez zmian, a gdy zwężasz okno, lista piosenek też się zwęża i wcześniej skraca tytuły, zostawiając więcej miejsca kartom.
- Okno można zmniejszyć do 1240×680 px; okładka kurczy się razem z oknem, a przyciski odtwarzania i sterowanie pozostają w całości widoczne.
- W trybie **Wstępnie posortowana** ranking pokazuje też strzałkę zmiany względem pozycji startowej: zielona `↑` — awans, czerwona `↓` — spadek, neutralny `-` — bez zmian.
- Na każdej karcie możesz zaznaczyć **Zaznacz do usunięcia** (obok checkboxa jest klikalne **?** z opisem). Wybór zapisuje się razem z głosem lub remisem; oznaczony utwór nadal bierze udział w porównaniach, a jego nazwa jest przekreślona w rankingu. Zostanie usunięty z playlisty podczas aktualizacji na Spotify. Oznaczenia możesz wyczyścić przyciskiem **Reset oznaczeń…**.
- Sesja każdej playlisty jest zapisywana lokalnie i wznawiana po ponownym uruchomieniu. Nowe utwory na playliście dostają rating startowy, a utwory usunięte z playlisty są pomijane (lub trwale usuwane z bazy, gdy zaznaczono **Usuń brakujące utwory z bazy** przy wyborze playlisty).
- Gdy Spotify podmienia utwór na wersję dostępną w Twoim rynku (relinkowanie), aplikacja rozpoznaje go po oryginalnym ID z playlisty. Dzięki temu historia porównań nie rozdziela się na dwie piosenki, a przycisk odtwarzania uruchamia właściwą pozycję. Przy pierwszej synchronizacji po aktualizacji wcześniej rozdzielone oceny są automatycznie scalane.

### 3. Odtwarzanie (opcjonalnie)

Na każdej karcie, przy dolnej krawędzi, są przyciski **▶ Od 0:00**, **▶ Od 1:00** i **▶ Od ¼**. Skróty klawiszowe i krótki opis działania pokazują się w dymkach po najechaniu myszą na aktywny przycisk (np. `Alt` + `←`/`→` dla **Od ¼**); same etykiety przycisków nie zawierają skrótów. W nagłówku znajdziesz wspólną **⏸ Pauza** (z dymkiem `↑`), checkbox **Auto-pauza** z **?** i status odtwarzania.

- Spotify musi być otwarty na aktywnym urządzeniu (telefonie lub komputerze). Aplikacja sama wybiera urządzenie i zapamiętuje ostatnie.
- **Auto-pauza** (domyślnie włączona) zatrzymuje muzykę po głosie lub remisie. Po odznaczeniu odtwarzanie trwa dalej.
- **▶ Od ¼** zaczyna odtwarzanie od 27% długości utworu (wartość `PLAY_QUARTER_START_PERCENT` w `src/defaults.py`) i działa także dla utworów krótszych niż 75 sekund; gdy długość utworu jest nieznana, odtwarza od początku.
- Utwory krótsze niż 75 sekund nie mają aktywnego przycisku **Od 1:00**.
- Klasyczne pliki lokalne nie mogą być odtwarzane przez Spotify — ich przyciski odtwarzania są nieaktywne. Współczesne pozycje „Local Files” Spotify działają jak zwykłe utwory.
- Błędy odtwarzania (brak Premium, brak aktywnego urządzenia, zamknięta aplikacja Spotify itp.) pojawiają się jako czytelny komunikat w nagłówku i nie blokują porównywania.
- Utwory niedostępne w Twoim rynku Spotify mają nieaktywne przyciski odtwarzania, a na karcie i w nagłówku pojawia się komunikat. Takie utwory nadal możesz porównywać i zapisywać na playliście. Nie dotyczy to odcinków ani plików lokalnych.

### 4. Zaktualizuj playlistę na Spotify

Przycisk **Aktualizuj na Spotify** po osiągnięciu progu jest wyróżniony kolorem, ale możesz go użyć w dowolnym momencie.

- Porządkuje pozycje utworów na Spotify według panelu rankingu oraz usuwa ze Spotify wszystkie wystąpienia utworów oznaczonych do usunięcia. Duplikaty piosenek zostaną umieszczone na końcu playlisty (również duplikaty rozpoznane po nazwie, gdy opcja **Duplikaty na podstawie nazw** jest włączona). 
- Zmiany dotyczą tylko obecnie wybranej playlisty.
- Oznaczone pliki lokalne i inne pozycje, których nie można usunąć, pozostają na playliście i nadal są oznaczone. Ze względu na ograniczenia API muszą one zostać usunięte z playlisty ręcznie.
- Przed zapisem aplikacja odświeża playlistę i uwzględnia ewentualne zmiany: nowe utwory dostają rating startowy, a usunięte znikają (z opcją **Usuń brakujące utwory z bazy** również trwale z lokalnej bazy).
- W trybie **Wstępnie posortowana** publikacja zmienia kolejność na Spotify, ale strzałki w rankingu nadal pokazują zmianę względem pierwotnej pozycji startowej. 
- Po udanej publikacji przycisk pozostaje nieaktywny do następnego porównania; po błędzie możesz od razu spróbować ponownie. Na czas publikacji głosowanie, odtwarzanie i zamykanie okna są zablokowane.

### 5. Reset ratingów i oznaczeń

Przycisk **Reset ratingów…** znajduje się po prawej stronie wiersza akcji. Przydaje się, gdy zmienił się użytkownik albo cała playlista została wymieniona.

- Przed resetem automatycznie powstaje kopia zapasowa danych w `data/backups/`.
- Reset przywraca aktywnym utworom stan startowy, czyści historię porównań i ustawia postęp na 0%. W trybie **Wstępnie posortowana** wszystkie strzałki w rankingu stają się neutralne.
- Reset nie zmienia playlisty na Spotify ani innych playlist. Jeśli **Auto-pauza** jest włączona, zatrzymuje też muzykę.

Przycisk **Reset oznaczeń…** czyści wyłącznie oznaczenia do usunięcia na bieżącej playliście. Ratingi i historia porównań pozostają bez zmian.

### 6. Import porównań z innych playlist

Przycisk **Importuj porównania z innych playlist** w nagłówku widoku sortowania przenosi wyniki porównań zapisane przy innych playlistach do aktualnie otwartej playlisty.

- Aplikacja przegląda porównania z pozostałych playlist (w kolejności chronologicznej) i kopiuje tylko te, których oba utwory znajdują się na bieżącej playliście.
- Utwory są dopasowywane po identyfikatorze Spotify, zapisanych aliasach (m.in. po relinkowaniu) oraz — gdy przy wyborze playlisty zaznaczono **Duplikaty na podstawie nazw** — po identycznym tytule, wykonawcach i czasie trwania. Porównania, których nie da się dopasować do dwóch różnych utworów bieżącej playlisty, są pomijane.
- Wynik każdego porównania (zwycięzca lub remis) zostaje zachowany, a ratingi ELO bieżącej playlisty są przeliczane od jej obecnych wartości na podstawie zaimportowanych wyników. Statystyki gier, zwycięstw i porażek również się aktualizują.
- Ponowne kliknięcie nie dubluje porównań, które już wcześniej zaimportowano z tego samego źródła.
- Zmiany dotyczą wyłącznie bieżącej playlisty w lokalnej bazie — inne playlisty i kolejność na Spotify pozostają bez zmian. Przed importem, jeśli są nowe porównania, tworzona jest kopia bazy w `data/backups/`.
- Przycisk jest niedostępny na czas publikacji. Wynik importu lub błąd pojawia się jako komunikat w obszarze statusu pod kontrolkami.

### 7. Nagłówek, automatyczne otwieranie playlisty i inne ustawienia

- Nagłówek widoku sortowania jest podzielony na dwie kolumny w tych samych miejscach co ranking i karty porównania. Nad rankingiem po lewej znajdują się nazwa playlisty oraz wiersz z jej ID i licznikami. Nad kartami po prawej, w górnym wierszu, są przyciski **Powrót do wyboru playlist**, checkbox **Otwieraj na tej playliście** (z **?**) oraz **Importuj porównania z innych playlist**, a przełącznik języka **EN | PL** i checkbox **Tooltipy** są zawsze po prawej stronie. W kolejnym wierszu po lewej znajduje się **Dobór par** (z **?**), a po prawej **Pauza** z checkboxem **Auto-pauza** (z **?**) bezpośrednio na lewo od niej. Pod nagłówkiem przebiega poziomy separator.
- **Otwieraj na tej playliście** (checkbox w nagłówku widoku sortowania): przy następnym starcie aplikacja od razu otworzy tę playlistę i pominie listę playlist. Ustawienie jest zapamiętywane.
- **Powrót do wyboru playlist** wraca do listy playlist i wyłącza **Otwieraj na tej playliście** (przy następnym starcie aplikacja znów pokaże listę playlist). Używa cache, jeśli była już wczytana w danej sesji. W przeciwnym razie lista zostanie pobrana aktualna ze Spotify.
- **Auto-pauza** jest zapamiętywana lokalnie.

### Pomoc w aplikacji: „?” i tooltipy

- Po najechaniu myszą na aktywny przycisk lub pole pojawia się po chwili dymek z krótkim opisem działania i (dla skrótów klawiszowych) przypisanym skrótem. Nieaktywne przyciski (np. zablokowane na czas publikacji, bez odtwarzacza albo przy za krótkim utworze) nie pokazują dymka; jeśli przycisk straci aktywność, gdy dymek jest widoczny, dymek znika.
- Przycisk **Aktualizuj na Spotify**, **Importuj porównania z innych playlist**, **Reset ratingów…** i **Reset oznaczeń…** mają dymki z samym opisem akcji (bez skrótu).
- Klikalne **?** przy checkboxach i opcjach otwiera przypięty dymek z dłuższym opisem. Jest otwarty tylko jeden taki dymek naraz; zamyka go ponowne kliknięcie **?**, kliknięcie w dowolnym innym miejscu lub `Esc`. Kliknięcie **?** nie zmienia wartości checkboxa.
- Dymek pola wyszukiwania (playlist lub rankingu) pojawia się tylko wtedy, gdy pole nie ma fokusu, i pokazuje wyłącznie `Enter` oraz `Shift+Enter`; `Esc`, `Ctrl+Backspace` i `Ctrl+Delete` działają standardowo i nie są wypisywane w dymku.
- Checkbox **Tooltipy** obok **EN | PL** wyłącza tylko dymki po najechaniu myszą — klikalne **?** działają nadal, a widoczny dymek hover znika od razu. Ustawienie jest wspólne dla obu widoków i zapamiętywane.

### Skróty klawiszowe

| Klawisz | Działanie |
|---|---|
| `←` / `→` | wybór lewego / prawego utworu |
| `↓` | remis bieżącej pary |
| `↑` | pauza odtwarzania |
| `Ctrl` + `Z` | cofnij ostatnie porównanie (jeśli spełnia warunki cofnięcia) |
| `Shift` + `←` / `→` | odtwórz lewy / prawy utwór od 0:00 |
| `Ctrl` + `←` / `→` | odtwórz lewy / prawy utwór od 1:00 |
| `Alt` + `←` / `→` | odtwórz lewy / prawy utwór od ¼ długości |
| `Enter` | w polu wyszukiwania: następne trafienie |
| `Shift` + `Enter` | w polu wyszukiwania: poprzednie trafienie (od ostatniego, wstecz z zawijaniem) |
| `Esc` | zamyka przypięty dymek **?** lub zdejmuje fokus z pola wyszukiwania |
| `Ctrl` + `Backspace` / `Delete` | w polu wyszukiwania: usuń słowo na lewo / na prawo |
