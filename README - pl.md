# Playlist ELO sorter

[English version](README.md)

Playlist ELO sorter pomaga uporządkować playlistę Spotify według Twoich preferencji. Porównujesz utwory parami, wybierając ten, który bardziej lubisz. Aplikacja tworzy ranking ([ELO](https://en.wikipedia.org/wiki/Elo_rating_system)), który możesz następnie zapisać na Spotify.

Postęp jest zapisywany lokalnie po każdym porównaniu, więc możesz przerwać pracę i wrócić do niej później.

## Wymagania

- Windows i Python 3.11.
- Dostęp do Spotify API: [Spotify Developer Dashboard](https://developer.spotify.com/dashboard).
- Konto Spotify Premium oraz uruchomiona aplikacja Spotify na telefonie lub komputerze — tylko jeśli chcesz korzystać z odtwarzania.

Porównywanie utworów i tworzenie rankingu działają bez Spotify Premium. Do aktualizacji playlisty na Spotify potrzebne jest konto z uprawnieniami do edycji playlist.

## Pierwsze uruchomienie

1. Skopiuj plik `.env.example` i nazwij kopię `.env`.
2. W pliku `.env` uzupełnij dane Spotify API: `SPOTIPY_CLIENT_ID`, `SPOTIPY_CLIENT_SECRET` oraz `SPOTIPY_CLIENT_URL`.
3. Zainstaluj zależności i uruchom aplikację:

   ```powershell
   python -m pip install -r requirements.txt
   python main.py
   ```

Przy pierwszym uruchomieniu otworzy się przeglądarka, w której trzeba zalogować się do Spotify i zezwolić aplikacji na dostęp do playlist.

## Jak korzystać z aplikacji

### 1. Wybierz playlistę

Po uruchomieniu zobaczysz swoje playlisty. Kliknij **Wybierz**, aby rozpocząć sortowanie wybranej playlisty. Jeśli lista została zaktualizowana w międzyczasie, użyj przycisku **Odśwież**.

Nad listą znajdują się opcje:

- **Wstępnie posortowana** (domyślnie wyłączona) — jeśli playlista nie ma jeszcze historii porównań, nadaje utworom początkowe oceny (ELO) zgodnie z ich kolejnością na playliście. Jeśli historia porównań już istnieje dla wybranej playlisty, opcja jest ignorowana i używane są zapisane oceny.
- **Duplikaty na podstawie nazw** (domyślnie włączona) — traktuje utwory o różnych identyfikatorach Spotify, ale tym samym tytule, wykonawcach i czasie trwania jako jeden utwór. Odznaczenie grupuje utwory wyłącznie po ID ze Spotify.
- **Usuń brakujące utwory z bazy** (domyślnie wyłączona) — trwale usuwa już porównane utwory z lokalnej bazy utwory, których nie ma już na playliście Spotify, razem z ich ocenami i historią porównań. 

Zmiany tych opcji obowiązują do zamknięcia aplikacji. Klikalne **?** przy każdej opcji pokazuje krótki opis.

Pole **Szukaj w playlistach** pozwala znaleźć playlistę po fragmencie nazwy (bez względu na wielkość liter i z polskimi znakami). `Enter` przechodzi do następnego trafienia, a `Shift+Enter` do poprzedniego. 

### 2. Porównuj utwory

Na ekranie sortowania zobaczysz dwie karty utworów. Wybierz ten, który uważasz za lepszy:

- **Wybieram** lub `←` / `→` — wybór lewego albo prawego utworu.
- **Remis** lub `↓` — gdy oba utwory podobają Ci się tak samo.
- **Cofnij** lub `Ctrl` + `Z` — cofnij ostatnie porównanie.

Po każdym wyborze pojawia się kolejna para, a ranking jest aktualizowany na bieżąco.

Remis wpływa na oceny mocniej niż w standarowym systemie ELO, a przy różnicy ocen co najmniej 2 punktów faworyt jest zmiana o co najmniej 1 punkt.

**Cofnij** przywraca poprzednie oceny i parę. Działa do 10 minut od porównania (konfigurowalne w `defaults.py`), dopóki oba utwory są nadal na playliście. Możesz cofać kolejne porównania, dopóki spełniają te warunki. Oznaczenia **Zaznacz do usunięcia** nie są zmieniane przy cofaniu. Po nieudanej próbie przycisk jest nieaktywny aż do następnego głosu. W trybie mini-turniej cofnięcie nie przywraca planu turnieju, więc kolejne pary mogą się różnić.

Na każdej karcie pod nazwą i czasem trwania widać aktualne ELO i liczbę gier, np. `1500 (5)`.

**Dobór par** pozwala wybrać sposób dobierania kolejnych pojedynków:

- **Mini-turniej (domyślny)** — wybiera grupę utworów z najmniejszą liczbą gier i rozgrywa w niej pary wewnątrz grupy. Po zaplanowanej liczbie gier wybiera nowy skład; Stara się nie powtarzać par jeśli to możliwe.
- **Nowe utwory** — wybiera utwór z najmniejszą liczbą gier i losowego przeciwnika.
- **Najmniej gier** — najpierw utwory z najmniejszą liczbą gier, potem pary grane rzadziej i o zbliżonym ELO.
- **Losowy** — wybiera pary losowo.
- **Zachowaj jedno** — zostawia jeden utwór z poprzedniej pary i dobiera mu losowo kolejnego przeciwnika.
- **Focus top / bottom / middle** — preferują utwory z góry, dołu lub środka rankingu (domyślnie 1/5 listy odpowiada za 80% ważonych wyborów (konfigurowalne w `defaults.py`), ale każdy utwór ma szansę). Każdy tryb ma dwa warianty: **oba z rozkładu** albo **jeden + losowy**.

Pasek postępu pokazuje, ile utworów osiągnęło minimalną liczbę porównań (domyślnie 10). Po osiągnięciu progu pojawia się status **Gotowe do sortowania** — nadal możesz porównywać dalej, aby doprecyzować wyniki. Procent rośnie tylko do osiągnięcia progu przez każdy utwór.

Panel **Ranking ELO** po lewej pokazuje aktualną kolejność, która zostanie zapisana na Spotify. Kolory oznaczają: zielony — zwycięzca ostatniego porównania, czerwony — przegrany, żółty — utwór bez porównań, neutralny — pozostałe. Przy każdym utworze widać pełny rekord `ELO (gry - W|L|D)`, np. `1520 (10 - 4|3|3)` — zwycięstwa są zielone, porażki czerwone, a remisy żółte. W trybie **Wstępnie posortowana** w rankingu widać też zmianę pozycji względem początku: `+N` (awans, zielony), `-N` (spadek, czerwony), `0` (bez zmian).

W nagłówku panelu rankingu znajduje się pole **Szukaj w utworach**. Wpisz fragment wykonawcy lub tytułu (bez względu na wielkość liter i z polskimi znakami) i naciśnij `Enter`, aby przejść do następnego trafienia; `Shift+Enter` przechodzi do poprzedniego. Zmiana tekstu czyści podświetlenie, a brak trafień zaznacza czerwona ramka pola. Gdy kursor jest w polu wyszukiwania, strzałki i inne skróty służą do edycji tekstu i nie wywołują głosowania, remisu ani odtwarzania.

Na każdej karcie możesz zaznaczyć **Zaznacz do usunięcia**. Wybór zapisuje się razem z głosem lub remisem; oznaczony utwór nadal bierze udział w porównaniach, a jego nazwa jest przekreślona w rankingu. Zostanie usunięty z playlisty podczas aktualizacji na Spotify. Oznaczenia możesz wyczyścić przyciskiem **Reset oznaczeń 'do usunięcia'**.

### 3. Odtwarzanie (opcjonalnie)

Na każdej karcie znajdziesz przyciski odtwarzania, a w nagłówku wspólną **Pauzę**, opcję **Auto-pauza** i status odtwarzania:

- **▶ Od 0:00** — rozpocznij odtwarzanie od początku utworu.
- **▶ Od 1:00** — rozpocznij odtwarzanie od pierwszej minuty (nieaktywny dla utworów krótszych niż 75 sekund).
- **▶ Od ¼** — rozpocznij odtwarzanie od około jednej czwartej długości utworu.
- **Auto-pauza** (domyślnie włączona) — zatrzymuje muzykę po głosie lub remisie.
- **Pauza** lub `↑` — ręczne zatrzymanie odtwarzania.

Spotify musi być otwarty na aktywnym urządzeniu (telefonie lub komputerze); aplikacja sama je wybierze i zapamięta ostatnie. Odtwarzanie wymaga konta Spotify Premium.

Klasyczne pliki lokalne oraz utwory niedostępne na Twoim rynku Spotify nie mogą być odtwarzane przez Spotify, a przyciski odtwarzania są nieaktywne.

Utwory niedostępne na Twoim rynku Spotify mają nieaktywne przyciski odtwarzania i komunikat na karcie. Nadal możesz je porównywać i zapisywać na playliście. Błędy odtwarzania nie blokują porównywania.

### 4. Zaktualizuj playlistę na Spotify

Gdy uznasz, że ranking jest gotowy, kliknij **Aktualizuj na Spotify**. Przycisk jest wyróżniony po osiągnięciu progu (konfigurowalny w `defaults.py`), ale możesz go użyć w dowolnym momencie.

- Aplikacja ustawia kolejność utworów zgodnie z rankingiem i usuwa wszystkie wystąpienia utworów oznaczonych do usunięcia. Duplikaty utworów trafiają na koniec playlisty.
- Oznaczone pliki lokalne i inne pozycje, których nie da się usunąć przez Spotify, pozostają na playliście i nadal są oznaczone — trzeba je usunąć ręcznie.
- Przed zapisem aplikacja odświeża playlistę i uwzględnia zmiany: nowe utwory dostają ocenę startową, a usunięte znikają (przy włączonej opcji **Usuń brakujące utwory z bazy** także trwale z lokalnej bazy).
- W trybie **Wstępnie posortowana** publikacja zmienia kolejność na Spotify, ale wskaźniki `+N`/`-N`/`0` nadal odnoszą się do pierwotnej pozycji startowej.
- Zmiany dotyczą tylko bieżącej playlisty.
- Po udanej publikacji przycisk jest nieaktywny do następnego porównania; po błędzie możesz od razu spróbować ponownie. Na czas aktualizacji głosowanie, odtwarzanie i zamykanie okna są zablokowane.

### 5. Reset ratingów i oznaczeń

- **Reset ocen** — zaczyna ranking od nowa: czyści historię porównań i przywraca utworom stan startowy (domyślny albo wg kolejności playlisty w trybie **Wstępnie posortowana**). Przed resetem powstaje kopia zapasowa w `data/backups/`. Reset nie zmienia playlisty na Spotify ani innych playlist.
- **Reset oznaczeń 'do usunięcia'** — czyści tylko oznaczenia **Zaznacz do usunięcia** na bieżącej playliście. Oceny i historia porównań zostają bez zmian.

Jeśli **Auto-pauza** jest włączona, reset ratingów zatrzymuje też odtwarzanie.

### 6. Import porównań z innych playlist

Przycisk **Importuj porównania z innych playlist** przenosi wyniki porównań zapisane przy innych playlistach do aktualnie otwartej playlisty.

- Kopiowane są tylko porównania, których oba utwory są na bieżącej playliście. Utwory są dopasowywane po identyfikatorze Spotify, aliasach i — gdy włączono **Duplikaty na podstawie nazw** — po tytule, wykonawcach i czasie trwania.
- Wynik porównania (zwycięzca lub remis) zostaje zachowany, a oceny ELO bieżącej playlisty są przeliczane od jej obecnych wartości.
- Ponowne kliknięcie nie dubluje już zaimportowanych porównań. Zmiany dotyczą wyłącznie bieżącej playlisty w lokalnej bazie; kolejność na Spotify się nie zmienia. Przed importem nowych porównań powstaje kopia zapasowa.
- Przycisk jest niedostępny na czas publikacji.

### 7. Ustawienia i pomoc

- **Otwieraj na tej playliście** — przy następnym uruchomieniu aplikacja od razu otworzy tę playlistę, pomijając listę playlist. **Powrót do wyboru playlist** wraca do listy i wyłącza tę opcję.
- **EN | PL** — zmienia język interfejsu. Domyślnie aplikacja uruchamia się po angielsku.
- **Podpowiedzi** — włącza lub wyłącza dymki podpowiedzi pokazywane po najechaniu myszą na przyciski.
- Klikalne **?** przy opcjach i przyciskach otwiera przypięty opis.

## Skróty klawiszowe

Wszyskie skróty są konfigurowalne w `ui/shortcuts.py`

| Skrót | Działanie |
|---|---|
| `←` / `→` | Wybierz lewy / prawy utwór |
| `↓` | Remis |
| `↑` | Pauza odtwarzania |
| `Ctrl` + `Z` | Cofnij ostatnie porównanie |
| `Shift` + `←` / `→` | Odtwórz lewy / prawy utwór od 0:00 |
| `Ctrl` + `←` / `→` | Odtwórz lewy / prawy utwór od 1:00 |
| `Alt` + `←` / `→` | Odtwórz lewy / prawy utwór od ¼ długości |
| `Enter` | W polu wyszukiwania: następne trafienie |
| `Shift` + `Enter` | W polu wyszukiwania: poprzednie trafienie |
| `Esc` | Zamknij przypięty opis **?** lub zdejmij fokus z pola wyszukiwania |
| `Ctrl` + `Backspace` / `Delete` | W polu wyszukiwania: usuń słowo na lewo / na prawo |

Gdy kursor jest w polu wyszukiwania, klawisze służą do edycji tekstu, a nie do głosowania ani odtwarzania.

## Dane i postęp

Ustawienia, historia porównań, kopie zapasowe i okładki są przechowywane w lokalnej bazie danych w katalogu `data/`. Dzięki temu możesz zamknąć aplikację i kontynuować sortowanie później.
