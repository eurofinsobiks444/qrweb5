# Aplikacja: Monitoring Sprzętu (Flask + SQLite)

Ten prototyp umożliwia:
- logowanie (administrator/użytkownik),
- zarządzanie sprzętem (admin): dodawanie, edycja, generowanie kodów QR,
- zmianę lokalizacji przez zeskanowanie/wpisanie kodu (użytkownik),
- podgląd historii zmian lokalizacji (admin).

## Szybki start

1) Zainstaluj Pythona 3.10+.
2) W katalogu projektu zainstaluj zależności:
```
pip install -r requirements.txt
```
3) Uruchom aplikację:
```
python app.py
```
4) Wejdź w przeglądarce na: http://127.0.0.1:5000

### Dane logowania (domyślne, tworzone przy pierwszym uruchomieniu)
- Administrator: **admin / admin123**
- Użytkownik (lokalizacja „Magazyn”): **user / user123**

## Skanowanie QR w prototypie
- Prototyp używa „symulacji skanowania”: w formularzu **Skanuj** wpisz lub wklej *numer wewnętrzny* urządzenia (ten sam, który jest w kodzie QR).
- Po pomyślnym „skanie” lokalizacja urządzenia automatycznie zmienia się na lokalizację przypisaną do zalogowanego użytkownika i dopisuje się wpis do historii.

## Generowanie QR
- W panelu administratora przy każdym sprzęcie jest przycisk **QR**. Pobierzesz PNG zawierające **nazwę** oraz **numer wewnętrzny**.
- Z treści QR: sam *numer wewnętrzny* urządzenia.

## Struktura bazy
SQLite z trzema tabelami:
- `users(id, username, password_hash, role, location)`
- `equipment(id, name, received_date, internal_number, serial_number, location, calibration_cert_no, last_calibration_date, next_calibration_date)`
- `location_history(id, equipment_id, from_location, to_location, changed_by, changed_at)`

## Uwaga
To jest prosty prototyp do testów lokalnych. Przed wdrożeniem produkcyjnym dodaj HTTPS, mocniejsze polityki haseł, walidacje i prawdziwe skanowanie QR z kamery.
