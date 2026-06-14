# Arduino Haberlesme ve Entegrasyon Rehberi

Bu dokuman Arduino tarafinin Raspberry Pi / kamera analiz ekibiyle nasil haberlesecegini tanimlar. Arduino ekibi yalnizca bant motoru, yakinlik sensoru ve ayirma servosundan sorumludur. Kamera analizi Arduino icinde yapilmaz; Raspberry Pi tarafindan yapilir.

## Arduino Sorumluluklari

Arduino su donanimlari yonetir:

- FC-51 veya benzeri IR yakinlik sensoru ile urun algilama
- DRV8825 suruculu NEMA17 step motor ile bant hareketi
- MG995 servo ile urunu kabul veya red kutusuna yonlendirme
- Raspberry Pi ile USB seri haberlesme

Arduino'nun ana dosyasi:

- `arduino/main/main.ino`

Ayni kod kolay test icin proje kokundeki `arduino_quality_control_main.ino` dosyasinda da tutulmustur.

Iki calisma modu hazir tutulmustur:

| Mod | Dosya | Davranis |
|---|---|---|
| Surekli bant modu | `arduino/main/main.ino` ve `arduino_quality_control_main.ino` | `TRIGGER` gonderilir, bant durmaz. |
| Durdur-analiz et modu | `arduino/variants/belt_stop/belt_stop.ino` ve `arduino_quality_control_belt_stop.ino` | `TRIGGER` gonderilir, bant durur; `SORT_READY` sonrasi devam eder. |

`arduino/legacy_modules` klasoru eski moduler Arduino denemelerini saklamak icindir. Aktif entegrasyonda kullanilmaz; Pi/kamera ekibi bu klasore gore haberlesme yazmamalidir.

## Pin Baglantilari

| Gorev | Arduino Pin | Aciklama |
|---|---:|---|
| DRV8825 DIR | D2 | Motor yonu |
| DRV8825 STEP | D3 | Step pulse |
| IR Sensor OUT | D4 | Urun algilama |
| DRV8825 ENABLE | D5 | Aktif LOW |
| Servo signal | D9 | Kabul/red ayirma servosu |
| Opsiyonel ikinci IR | D7 | Kodda varsayilan kapali |

Notlar:

- DRV8825 `ENABLE` pini aktif LOW kabul edilmistir.
- FC-51 sensor icin varsayilan algilama seviyesi LOW kabul edilmistir.
- Servo kabul acisi `0` derece, red acisi `90` derece olarak ayarlanmistir.

## Seri Port Ayarlari

Raspberry Pi tarafinda seri port su ayarlarla acilmalidir:

- Baud rate: `115200`
- Data bits: `8`
- Parity: `None`
- Stop bits: `1`
- Line ending: `\n`

Arduino her komutu satir bazli okur. Pi tarafindan gonderilen her komut newline ile bitmelidir.

Ornek:

```text
BELT_START\n
SORT_REJECT\n
```

## Pi -> Arduino Komutlari

| Komut | Anlam | Arduino Cevabi |
|---|---|---|
| `BELT_START` | Bandi baslatir | `BELT_OK` |
| `BELT_STOP` | Bandi durdurur | `BELT_OK` |
| `BELT_SPEED:<us>` | Step hizini ayarlar | `BELT_OK` veya `ERR:BAD_SPEED` |
| `BELT_DIR:0` | Ileri yon | `BELT_OK` |
| `BELT_DIR:1` | Ters yon | `BELT_OK` |
| `SORT_PASS` | Urunu kabul kutusuna yonlendirir | `SORT_OK`, sonra `SORT_READY` |
| `SORT_REJECT` | Urunu red kutusuna yonlendirir | `SORT_OK`, sonra `SORT_READY` |
| `STATUS` | Arduino durumunu sorar | `STATUS:...` |

Hiz araligi:

```text
BELT_SPEED:200   -> en hizli izin verilen deger
BELT_SPEED:5000  -> en yavas izin verilen deger
BELT_SPEED:1000  -> varsayilan deger
```

`BELT_SPEED` degeri mikrosaniye cinsindendir. Deger kuculdukce motor daha hizli step alir.

## Arduino -> Pi Mesajlari

| Mesaj | Anlam |
|---|---|
| `TRIGGER` | IR sensor urun algiladi. Pi kamera analizini baslatmalidir. |
| `BELT_OK` | Bant komutu kabul edildi. |
| `SORT_OK` | Servo komutu kabul edildi ve hareket basladi. |
| `SORT_READY` | Servo hedef konuma oturdu. Pi bu mesaji beklemelidir. |
| `ERR:<reason>` | Komut veya parametre hatasi. |

## Ortak Baslangic Akisi

Raspberry Pi ekibi iki modda da su baslangic akisini kullanmalidir:

1. Seri portu `115200` baud ile ac.
2. Bandi baslatmadan once yon ve hiz ayarla.

```text
BELT_DIR:0
BELT_SPEED:1000
BELT_START
```

3. Arduino'dan `TRIGGER` mesajini bekle.
4. `TRIGGER` gelince kamera goruntusunu al ve defect analizini yap.
5. Analiz sonucu normalse `SORT_PASS`, defect ise `SORT_REJECT` gonder.
6. Arduino'dan `SORT_READY` mesajini bekle.
7. Yeni `TRIGGER` mesajlari icin beklemeye devam et.

## Mod A: Surekli Bant

Kullanilacak Arduino dosyasi:

- `arduino/main/main.ino`
- veya proje kokunde `arduino_quality_control_main.ino`

Bu modda:

- Arduino `TRIGGER` gonderdiginde bant durmaz.
- Urun kamera acisinda yaklasik 1-2 saniye kalacak sekilde mekanik yerlesim ve bant hizi ayarlanmalidir.
- Pi tarafi bu pencere icinde analiz yapip urun ayirma noktasina ulasmadan once karar komutunu gondermelidir.
- Gec karar gelirse servo dogru aciya gitse bile urun fiziksel olarak kacirilabilir.

Surekli bant modu icin beklenen karar komutlari:

```text
SORT_PASS
```

veya

```text
SORT_REJECT
```

Kod ayari:

```cpp
#define STOP_BELT_ON_TRIGGER 0
```

## Mod B: Durdur-Analiz Et

Kullanilacak Arduino dosyasi:

- `arduino/variants/belt_stop/belt_stop.ino`
- veya proje kokunde `arduino_quality_control_belt_stop.ino`

Bu modda:

- Arduino `TRIGGER` gonderdiginde bandi durdurur.
- Pi tarafi daha stabil bir goruntu alabilir.
- Pi analizi bitirince `SORT_PASS` veya `SORT_REJECT` gonderir.
- Arduino servoyu hareket ettirir, `SORT_READY` gonderir ve bant daha once calisiyorsa otomatik devam ettirir.
- Pi tarafinin her urunden sonra tekrar `BELT_START` gondermesi gerekmez.

Kod ayari:

```cpp
#define STOP_BELT_ON_TRIGGER 1
```

Bu mod demo ve ilk entegrasyon icin daha guvenlidir. Surekli bant modu ise mekanik mesafe, kamera hizi ve servo zamanlamasi dogru ayarlandiginda daha hizli calisir.

## Pi Tarafi Icin Ornek Pseudocode

```c
serial_open("/dev/ttyACM0", 115200);

send_line("BELT_DIR:0");
send_line("BELT_SPEED:1000");
send_line("BELT_START");

while (system_running) {
    line = read_line();

    if (line == "TRIGGER") {
        bool defective = run_camera_analysis();

        if (defective) {
            send_line("SORT_REJECT");
        } else {
            send_line("SORT_PASS");
        }
    }

    if (line == "SORT_READY") {
        // Servo hedef pozisyona ulasti.
        // Yeni urun icin beklemeye devam edilebilir.
    }

    if (starts_with(line, "ERR:")) {
        log_error(line);
    }
}
```

## Zamanlama ve Bekleme Kurallari

- Pi, `TRIGGER` aldiktan sonra mutlaka bir `SORT_PASS` veya `SORT_REJECT` cevabi gondermelidir.
- Surekli bant modunda analiz ve karar suresi mekanik gecis suresinden kisa olmalidir.
- Surekli bant modunda kamera gorus alani ile servo ayirma noktasi arasindaki mesafe, kamera ekibine en az 1-2 saniyelik karar penceresi vermelidir.
- Durdur-analiz et modunda bant `TRIGGER` sonrasi durdugu icin kamera ekibi daha rahat analiz yapabilir; yine de karar komutu gonderilmeden sistem bir sonraki urune gecemez.
- Pi, `SORT_OK` mesajini bilgilendirme olarak kullanabilir.
- Pi, urunun ayrildigindan emin olmak icin `SORT_READY` mesajini beklemelidir.
- Servo varsayilan oturma suresi Arduino tarafinda `500 ms` olarak ayarlanmistir.
- IR sensor tekrar tetikleme korumasi `800 ms` olarak ayarlanmistir.

## Hata Mesajlari

| Mesaj | Sebep |
|---|---|
| `ERR:BAD_CMD` | Bilinmeyen komut |
| `ERR:BAD_SPEED` | Hiz aralik disinda |
| `ERR:BAD_DIR` | Yon `0` veya `1` degil |
| `ERR:LINE_TOO_LONG` | Seri satir tamponu asti |

Pi ekibi hata mesajlarini loglamali ve gerekiyorsa sistemi guvenli duruma almalidir.

## Kalibrasyon Noktalari

Mekanik sisteme gore Arduino kodunda su sabitler ayarlanabilir:

```cpp
#define CONVEYOR_DEFAULT_SPEED_US  1000
#define BIN_ACCEPTED_DEG           0
#define BIN_REJECTED_DEG           90
#define SERVO_SETTLE_MS            500
#define SENSOR_RETRIGGER_MS        800
#define STOP_BELT_ON_TRIGGER       0
```

`STOP_BELT_ON_TRIGGER` degeri `0` ise sistem surekli akan bant modundadir. Deger `1` ise durdur-analiz et modu kullanilir.

Surekli bant modunda urun servo noktasina karar gelmeden ulasiyorsa mekanik mesafe artirilmali, `BELT_SPEED` yavaslatilmali veya kamera analizi hizlandirilmalidir. Kamera goruntusu bulaniksa `BELT_SPEED` yavaslatilabilir veya kamera tarafinda daha kisa pozlama/uygun aydinlatma kullanilabilir.

Durdur-analiz et modunda urun kamera acisinda duracagi icin analiz suresi daha esnektir. Ancak seri karar komutu gelmezse Arduino bant hareketini otomatik devam ettirmez.

## Kabul Kriteri

Arduino tarafi su testleri gecmelidir:

- `BELT_START` komutuyla motor hareket eder.
- `BELT_STOP` komutuyla motor durur.
- Sensor urun algilayinca Pi tarafina tam olarak `TRIGGER` gonderilir.
- `SORT_PASS` gelince servo kabul acisina gider.
- `SORT_REJECT` gelince servo red acisina gider.
- Servo hareketinden sonra `SORT_READY` gonderilir.
- Defect analizi Pi tarafinda degisse bile Arduino protokolu degismez.

## Yerel Simulasyon Testi

Bu projede Arduino CLI kurulu olmasa bile seri protokol akisini test etmek icin masaustu sim testleri eklenmistir:

- `arduino/sim/Arduino.h`
- `arduino/sim/Servo.h`
- `arduino/sim/desktop_sim.cpp`

Windows uzerinde MinGW `g++` varsa su komutla derlenebilir:

```powershell
g++ -std=c++17 -I CENG-Project-main\arduino\sim CENG-Project-main\arduino\sim\desktop_sim.cpp -o CENG-Project-main\arduino\sim\desktop_sim.exe
```

Sonra test calistirilir:

```powershell
.\CENG-Project-main\arduino\sim\desktop_sim.exe
```

Beklenen basarili cikti:

```text
BELT_OK
BELT_OK
BELT_OK
TRIGGER
SORT_OK
SORT_READY
STATUS:BELT=RUN,SPEED=1000,SERVO=90,READY=1
Arduino desktop simulation passed.
```

Bu test gercek motor veya servo fizigini simule etmez. Amaci Arduino kodunun seri komut eslesmesini, sensor tetikleme mantigini, servo hazir mesajini ve bant tekrar baslatma akisini dogrulamaktir.

Not: Simulasyon varsayilan olarak `arduino/main/main.ino` dosyasini, yani surekli bant modunu test eder. Durdur-analiz et modu icin ayni protokol kullanilir; fark sadece `TRIGGER` sonrasi Arduino'nun bandi durdurmasidir.
