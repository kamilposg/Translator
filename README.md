# Translator

Aplikacja napisana w języku Python (PyQt6 + QtWebEngine) przeznaczona do przeglądania, analizowania, tłumaczenia offline oraz generowania raportów z konwersacji (PDF i HTML).

UWAGA

W tej wersji aplikacja wspiera jedynie obsługę prostych modeli dwujęzycznych typu MarianMT. Obecnie nie są wspierane modele wielojęzyczne np. typu MAMMOTH. 

---

## Szybki start

1. Upewnij się, że w katalogu głównym projektu znajduje się plik **`main.py`**, **`requirements.txt`** oraz katalog **`resources/`**.
2. Uruchom odpowiedni skrypt instalacyjny:
   * **Windows:** Kliknij dwukrotnie plik `install_windows.bat`.
   * **Linux:** W terminalu wykonaj `./install_linux.sh`.

Skrypty automatycznie utworzą wirtualne środowisko (`venv`) oraz zainstalują niezbędne biblioteki.

---

## Instrukcja obsługi i funkcjonalności

### 1. Jak dodawać i konfigurować modele językowe
Aplikacja automatycznie skanuje katalog `resources/models` w poszukiwaniu folderów z modelami translacyjnymi (np. opartymi na architekturze MarianMT).

* **Krok 1:** Umieść pobrany katalog modelu [najlepiej całe repozytorium git] (zawierający wagi np. `pytorch_model.bin` lub `model.safetensors`, plik konfiguracyjny `config.json` oraz tokenizator) wewnątrz ścieżki:
  `resources/models/[nazwa_twojego_modelu]/`
* **Krok 2 (Konfiguracja języków - plik `languages.json`):**
  W katalogu głównym projektu `/resources` znajduje się szablon pliku konfiguracyjnego. Skopiuj plik `languages.json` do katalogu swojego modelu językowego i dostosuj jego zawartość. Na tej podstawie aplikacja rozpoznaje wspierane przez dany model języki do tłumacznia.

Przykład zawartości `languages.json` dla modelu tłumaczącego z języka hiszpańskiego na polski:
```json
{
  "source": "es",
  "targets": [
    {"code": "pl", "label": "Hiszpański (es) ➔ Polski (pl)"}
  ]
}
```

### 2. Otwieranie konwersacji (Katalog lub ZIP)
Katalog: Kliknij przycisk "📁 Otwórz katalog" na górnym pasku i wskaż folder zawierający plik chat-0.txt (lub główny katalog zawierający podkatalogi z czatami).

Archiwum ZIP: Kliknij przycisk "📦 Otwórz plik ZIP" i wskaż spakowane archiwum z konwersacjami. Aplikacja automatycznie rozpakuje je do bezpiecznego folderu tymczasowego.

### 3. Tłumaczenie treści
Po wczytaniu czatu wybierz w panelu bocznym Język źródłowy oraz Język docelowy.

Wybierz odpowiednią ścieżkę / model tłumaczenia z listy rozwijanej (aplikacja automatycznie wykrywa modele bezpośrednie lub buduje łańcuchy tłumaczeniowe np. przez język angielski).

Możesz przetłumaczyć wszystkie wiadomości (przycisk "Tłumacz wszystkie") lub zaznaczyć wybrane wiadomości za pomocą pól wyboru (checkboxów) obok dymków i kliknąć "Tłumacz zaznaczone".

Po zakończeniu tłumaczenia możesz zapisać wyniki na stałe do pliku translations.json w folderze czatu za pomocą przycisku "💾 Zapisz tłumaczenia".

### 4. Tworzenie raportów
W panelu bocznym kliknij przycisk "📊 Utwórz raport...", co otworzy zaawansowany kreator w formie okna dialogowego.

Wpisz nazwę katalogu wynikowego oraz nazwę pliku raportu.

Wskaż miejsce zapisania na dysku za pomocą przycisku "Przeglądaj".

Zaznacz interesujące Cię formaty raportu (HTML i/lub PDF).

Opcjonalnie zaznacz opcję dołączania załączników (dla HTML załączniki zostaną skopiowane do dedykowanego podkatalogu, a dla PDF zostaną poprawnie osadzone).

Kliknij "Generuj".