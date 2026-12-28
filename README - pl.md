# Spotify Sorter

[English version](README.md)

Spotify Sorter pomaga posortowć playlisty na Spotify po ulubionych utworach, porównując piosenki parami. Wybierasz utwór, który bardziej lubisz, a aplikacja aktualizuje lokalne ratingi ELO. Gdy kolejność topki jest gotowa, możesz zapisać ją z powrotem na Spotify. Postęp jest zapisywany lokalnie, więc możesz zamknąć apliakcję i wrócić do niej później.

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
Jeśli chceszzmienić jakieś paramatry (np. parametry używane do liczenia ELO) to znajdują się wszyskie w `defaults.py` 

## Język i kopiowanie tekstu

- Aplikacja domyślnie uruchamia się po angielsku. Przełącznik **EN | PL** na ekranie wyboru playlisty i w widoku sortowania zmienia język; wybór jest zapamiętywany.

## Jak używać

### 1. Wybierz playlistę

Przy pierwszym uruchomieniu Spotify otworzy przeglądarkę w celu autoryzacji.

Po starcie zobaczysz listę swoich playlist (prywatnych i współdzielonych). Ostatnio wybrana playlista jest podświetlona. Kliknij **Odśwież**, aby ponownie pobrać listę, albo **Wybierz** na wybranej playliście, aby przejść do sortowania.

Nad listą znajdują się checkboxy:

- **Wstępnie posortowana** — jeśli playlista nie ma jeszcze historii porównań, zaznaczenie nadaje utworom początkowe ratingi zgodnie z ich kolejnością na playliście. Jeśli playlista ma już historię porównań, ustawienie jest ignorowane i używane są zapisane ratingi. Tryb jest pamiętany dla każdej playlisty; po resecie ratingów zostanie zastosowany ponownie.
- **Duplikaty na podstawie nazw** (domyślnie zaznaczony) — utwory o różnych identyfikatorach Spotify, ale tym samym tytule, wykonawcach i czasie trwania są traktowane jako jeden utwór (wspólne ELO, dodatkowe wystąpienia trafiają na koniec playlisty podczas aktualizacji). Odznaczenie grupuje utwory wyłącznie po identyfikatorze.
- **Usuń brakujące utwory z bazy** (domyślnie odznaczony) — przy wczytaniu playlisty trwale usuwa z lokalnej bazy utwory, których nie ma już na playliście Spotify, razem z ich ratingiem i historią porównań. Nie dotyczy innych playlist. Po odznaczeniu brakujące utwory są tylko dezaktywowane, a ich historia zostaje zachowana.
- Stan tych opcji jest pamiętany tylko do zamknięcia aplikacji (przy automatycznym otwarciu playlisty duplikaty po nazwach są włączone, a usuwanie brakujących wyłączone).

### 2. Porównuj utwory

Na ekranie sortowania widzisz dwie karty utworów. Wybierz ten, który bardziej lubisz, przyciskiem **Wybieram** albo klawiszem `←` / `→`. Jeśli utwory są równie dobre, kliknij **Remis** albo naciśnij `↓`. Remis zmienia rating mocniej niż zwykłe porównanie (podwójny współczynnik K), a gdy oceny różnią się o co najmniej 2 punkty (licząc z zaokrąglonych wartości widocznych w rankingu), każda strona zmienia się o co najmniej 1 punkt — faworyt traci, a słabszy zyskuje. Remis utworów z równym ratingiem nie zmienia ocen.

- Po każdym wyborze kolejna para pojawia się automatycznie.
- Na każdej karcie pod czasem trwania widać obecne ELO i liczbę gier w formacie `1500 (5)` — tak samo jak w rankingu.
- **Dobór par** oferuje: **Mini-turniej (domyślny)** — wybiera mniejsze grupy utworów z najmniejszą liczbą gier i rozgrywa w nich pary według harmonogramu round-robin (metoda kołowa), żeby najpierw pokryć wszystkie unikalne pary; jeśli turniej ma więcej gier niż unikalnych par, gra dalej w tym samym składzie z powtórzeniami; **Nowe utwory** — wybiera jeden utwór z najmniejszą liczbą gier i losowego przeciwnika spośród pozostałych (nowy utwór może być porównywany wielokrotnie, dopóki ma najmniej gier); **Najmniej gier** — wybiera parę o najmniejszej łącznej liczbie gier (utwór z mniejszą liczbą gier zawsze trafia do pary przed dwoma utworami z większą liczbą gier), potem preferuje pary grane rzadziej i najbliższe ratingiem; **Losowy** — wybiera pary przypadkowo; **Zachowaj jedno** — zostawia jeden utwór z poprzedniej pary i dobiera mu kolejnego przeciwnika. Dodatkowo dostępnych jest sześć trybów **Focus**: **Focus top**, **Focus bottom** i **Focus middle** preferują odpowiednio górę, dół lub środek rankingu (domyślnie 1/5 listy odpowiada za 80% ważonych wyborów, każdy utwór ma niezerową szansę). Każdy z nich ma dwa warianty: **oba z rozkładu** (oba utwory pary losowane z rozkładu) oraz **jeden + losowy** (jeden utwór z rozkładu, drugi losowo spośród pozostałych).
- Pasek postępu pokazuje, ile utworów ma już minimalną liczbę porównań (domyślnie 5) do osiągnięcia sensownych wyników. Po osiągnięciu progu pojawia się status **Gotowe do sortowania** — nadal możesz porównywać dalej, aby doprecyzować wyniki. Procent postępu uwzględnia każdy aktywny utwór do progu (nadwyżka ponad próg nie zwiększa procentu; duplikaty i utwory spoza playlisty nie są liczone). Procent jest zaokrąglany w dół, więc `100%` pojawia się dopiero po osiągnięciu progu przez wszystkie utwory. W wierszu statystyk, obok aktywnych utworów i plików lokalnych, pokazywana jest też liczba utworów nieaktywnych — bez dostępnego odtwarzania (klasyczne pliki lokalne, utwory bez URI oraz niedostępne w Twoim rynku Spotify).
- Po lewej stronie znajduje się panel **Ranking ELO** z aktualną kolejnością, która zostanie zapisana na Spotify. Panel służy tylko do podglądu. Kolory oznaczają: zielony — zwycięzca ostatniego porównania, czerwony — przegrany, żółty — utwór bez porównań, neutralny — pozostałe.
- Panel rankingu dopasowuje szerokość do okna: przy domyślnym rozmiarze pozostaje bez zmian, a gdy zwężasz okno, lista piosenek też się zwęża i wcześniej skraca tytuły, zostawiając więcej miejsca kartom.
- Okno można zmniejszyć do 1240×680 px; okładka kurczy się razem z oknem, a przyciski odtwarzania i sterowanie pozostają w całości widoczne.
- W trybie **Wstępnie posortowana** ranking pokazuje też strzałkę zmiany względem pozycji startowej: zielona `↑` — awans, czerwona `↓` — spadek, neutralny `-` — bez zmian.
- Na każdej karcie możesz zaznaczyć **Zaznacz do usunięcia**. Wybór zapisuje się razem z głosem lub remisem; oznaczony utwór nadal bierze udział w porównaniach, a jego nazwa jest przekreślona w rankingu. Zostanie usunięty z playlisty podczas aktualizacji na Spotify. Oznaczenia możesz wyczyścić przyciskiem **Reset oznaczeń…**.
- Sesja każdej playlisty jest zapisywana lokalnie i wznawiana po ponownym uruchomieniu. Nowe utwory na playliście dostają rating startowy, a utwory usunięte z playlisty są pomijane (lub trwale usuwane z bazy, gdy zaznaczono **Usuń brakujące utwory z bazy** przy wyborze playlisty).
- Gdy Spotify podmienia utwór na wersję dostępną w Twoim rynku (relinkowanie), aplikacja rozpoznaje go po oryginalnym ID z playlisty. Dzięki temu historia porównań nie rozdziela się na dwie piosenki, a przycisk odtwarzania uruchamia właściwą pozycję. Przy pierwszej synchronizacji po aktualizacji wcześniej rozdzielone oceny są automatycznie scalane.

### 3. Odtwarzanie (opcjonalnie)

Na każdej karcie są przyciski **▶ Od 0:00** i **▶ Od 1:00** przy dolnej krawędzi oraz **▶ Od ¼** w lewym górnym rogu (z podpowiedzią skrótu `Alt` + `←`/`→`). W nagłówku znajdziesz wspólną **⏸ Pauza**, checkbox **Auto-pauza** i status odtwarzania.

- Spotify musi być otwarty na aktywnym urządzeniu (telefonie lub komputerze). Aplikacja sama wybiera urządzenie i zapamiętuje ostatnie.
- **Auto-pauza** (domyślnie włączona) zatrzymuje muzykę po głosie lub remisie. Po odznaczeniu odtwarzanie trwa dalej.
- **▶ Od ¼** zaczyna odtwarzanie od 27% długości utworu (wartość `PLAY_QUARTER_START_PERCENT` w `defaults.py`) i działa także dla utworów krótszych niż 75 sekund; gdy długość utworu jest nieznana, odtwarza od początku.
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

- Nagłówek widoku sortowania jest podzielony na dwie kolumny w tych samych miejscach co ranking i karty porównania. Nad rankingiem po lewej znajdują się nazwa playlisty oraz wiersz z jej ID i licznikami. Nad kartami po prawej, w górnym wierszu, są przyciski **Powrót do wyboru playlist**, checkbox **Otwieraj na tej playliście** oraz **Importuj porównania z innych playlist**, a przełącznik języka **EN | PL** jest zawsze po prawej stronie. W kolejnym wierszu po lewej znajduje się **Dobór par**, a po prawej **Pauza** z checkboxem **Auto-pauza** bezpośrednio na lewo od niej. Pod nagłówkiem przebiega poziomy separator.
- **Otwieraj na tej playliście** (checkbox w nagłówku widoku sortowania): przy następnym starcie aplikacja od razu otworzy tę playlistę i pominie listę playlist. Ustawienie jest zapamiętywane.
- **Powrót do wyboru playlist** wraca do listy playlist i wyłącza **Otwieraj na tej playliście** (przy następnym starcie aplikacja znów pokaże listę playlist). Używa cache, jeśli była już wczytana w danej sesji. W przeciwnym razie lista zostanie pobrana aktualna ze Spotify.
- **Auto-pauza** jest zapamiętywana lokalnie.

### Skróty klawiszowe

| Klawisz | Działanie |
|---|---|
| `←` / `→` | wybór lewego / prawego utworu |
| `↓` | remis bieżącej pary |
| `↑` | pauza odtwarzania |
| `Shift` + `←` / `→` | odtwórz lewy / prawy utwór od 0:00 |
| `Ctrl` + `←` / `→` | odtwórz lewy / prawy utwór od 1:00 |
| `Alt` + `←` / `→` | odtwórz lewy / prawy utwór od ¼ długości |
