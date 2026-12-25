"""Как робот называет пьесу вслух (rob_box_project#3577): настоящие строки каталога PDMX и то, что надо сказать.

Строки взяты из каталога партитур робота дословно (139 549 штук), с его ошибками: одни робот прочёл вслух в декабре
2026, другие — самые просматриваемые из тех, ради которых стоит правило ``spoken_title``.
"""

from __future__ import annotations

import pytest

from rob_box_music import knowledge as kn
from rob_box_music.spoken_title import author_name, fix_mojibake, spoken_title

#: Робот сказал это вслух: «Let it Snow: Leadsheet», «… (Recorder)», «My Way Ùع تØ…», автор «Misc tunes».
HEARD = [
    ("Let it Snow - Leadsheet", "Frank Sinatra", ("Let it Snow", "Frank Sinatra")),
    ("Let it Snow - A Cappella SATB", "Frank Sinatra", ("Let it Snow", "Frank Sinatra")),
    ("Flight of the Bumblebee - Rimsky-Korsakov (Recorder)", "Nikolai Rimsky-Korsakov (1844-1908)",
     ("Flight of the Bumblebee", "Римский-Корсаков")),
    ("Moonlight Sonata for trumpet quartet", "Ludwig van Beethoven MysteriousCircles",
     ("Moonlight Sonata", "Бетховен")),
    ("Come As You Are (Unplugged) - Nirvana (Full Transcription)", "Nirvana", ("Come As You Are", "Nirvana")),
    ("Jingle Bells (The BrassTactics Way)", "James Pierpont", ("Jingle Bells", "James Pierpont")),
    ("Kalinka", "Tradizionale Russa", ("Kalinka", "")),
    ("IMPERIAL GUARDS MARCH", "Misc tunes", ("Imperial Guards March", "")),
    ("Frank Sinatra - My Way \xd9\xd8\xb9 \xd8\xaa\xd8\xd9\xd8\xd8\xaa \xd9\xd8\xd9\xd8 "
     "\xd8\xd9\xd8\xba\xd9\xd8\xd9\xd8\xd8\xd8\xd8\xb9\xd8 \xd8\xd9\xd8\xb2\xd9\xd9 "
     "\xd8\xd9\xd8\xd9\xd9\xd9\xd9\xd8\xd9\xd9\xd8\xd8\xd8",
     "Frank Sinatra", ("My Way", "Frank Sinatra")),
]

#: Поле каталога с обломками кодировки, ударениями, ссылками, разметкой, потерянными буквами и пробелами.
TEXT = [
    ("Катю\u0301ша (Katyusha)", "Composer: Matvei Blanter Arranger: Igor Santander", ("Катюша", "Блантер")),
    ("Госуда\u0301рственный гимн Росси\u0301йской Федера\u0301ции", "A. Aleksandrov",
     ("Государственный гимн Российской Федерации", "Александров")),
    ("Щедрик (Shchedryk)", "Mykola Leontovych", ("Щедрик", "Леонтович")),
    ("8. Waltz Childrens Album Tchaikovsky", "П.И. Чайковский", ("Waltz Childrens Album", "Чайковский")),
    ("ãUnravelã", "Kitseru", ("Unravel", "Kitseru")),
    ("Pääsiäisriemua - Tatu Kantola", "Tatu Kantola", ("Pääsiäisriemua", "Tatu Kantola")),
    ("Highland Cathedral - Du bes die Stadt...", "Bläck Fööss",
     ("Highland Cathedral: Du bes die Stadt", "Bläck Fööss")),
    ("Amar pelos dois", "Lu?sa Sobral", ("Amar pelos dois", "Lusa Sobral")),
    ("(C'\\'e la) Luna Mezzo Mare", "Misc tunes", ("C e la Luna Mezzo Mare", "")),
    ("\\vZalna Majka", "Misc tunes", ("Zalna Majka", "")),
    ("Acordes adyacentes", "leccionesdepiano.net", ("Acordes adyacentes", "")),
    ("Over the Top (Constellations)",
     "Tom Brierhttps://musescore.com/user/32597310/scores/5869869Transcribed from:Album: Constellations Track "
     "1: Over the Top",
     ("Over the Top (Constellations)", "Tom Brier")),
    ("Seorita_-_Shawn_Mendes__Camilla_Cabello Violin solo", "Shawn Mendes & Camilla Cabello",
     ("Seorita", "Shawn Mendes & Camilla Cabello")),
    ("HAPPY BIRTHDAY - Piano", "Patty Hill & Mildred J.Hill", ("Happy Birthday", "Patty Hill & Mildred J. Hill")),
    ("Cups SATB A Cappella", "arr. by Esther Finney", ("Cups", "")),
    ("Royals SSAA a capella", "Lorde", ("Royals", "Lorde")),
    ("VOCALOID-Rolling Girl(\xe3\xe3\xbc\xe3\xaa\xe3\xb3\xe3\xe3\xbc\xe3)", "wowaka",
     ("VOCALOID-Rolling Girl", "wowaka")),
    ("WHAM Last Christmas Piano Antje Gu\xccnther C-Major", "George Michael",
     ("WHAM Last Christmas Piano Antje Gunther C-Major", "George Michael")),
    ("Haikyuu!! - Tsuyoku Nare / \xe3\xe3\xe3\xe3\xe3\xbc!! - \xe5\xbc\xe3\xe3\xaa\xe3", "Yuuki Hayashi",
     ("Haikyuu!!: Tsuyoku Nare", "Yuuki Hayashi")),
]

#: Поле автора само по себе: подписи, слипшиеся строки, «никто» («Misc tunes» — 43 % каталога).
FIELDS = [
    ("Urheber: Henry PurcellErstbeleg: 1667 (Komponiert)", "Henry Purcell"),
    ("Urheber unbekannt 1720 belegt", ""),
    ("Unattributedmoderate", ""),
    ("E Minor / Traditional", ""),
    ("Partition par Ritsh", ""),
    ("Anonymus 13. Jhd.", ""),
    ("Paroles et musique : tradition antérieure au XVIIIe siècle", ""),
    ("arr. by Estelle Luong", ""),
    ("Misc tunes", ""),
    ("F MajorLouis Bourgeois 1560", "Louis Bourgeois"),
    ("Attributed to J. S. Bach", "J. S. Bach"),
    ("AC/DC", "AC/DC"),
    ("C418Arranged by FerretFire", "C418"),
    ("HONNEArr. by Liam Hinzman", "Honne"),
    ("Original Composer:BeethovenArranged by James Kan", "Beethoven"),
    ("By Takahiro ObataArr: Torby Brand", "Takahiro Obata"),
    ("Composer: Yugo Kanno Arr. ZET", "Yugo Kanno"),
    ("MusicSonya Belousova & Giona Ostinelli", "Sonya Belousova & Giona Ostinelli"),
    ("Martin O'DonnellMichael SalvatoriTranscribed by Aaron Carrette", "Martin O'Donnell"),
    ("Comedian Harmonists", "Comedian Harmonists"),
    ("My Chemical Romance", "My Chemical Romance"),
    ("Trans-Siberian Orchestra", "Trans-Siberian Orchestra"),
    ("C418", "C418"),
    ("The Beatles", "The Beatles"),
    ("Longways for as many as will", ""),
    ("Wilhelm the composer", ""),
]

#: Автор рядом с названием: аранжировщик, замечание и номер — не автор, автор слов — после композитора.
AUTHORS = [
    ("Apologize (Original Version) - OneRepublic",
     "Words and Music byRYAN TEDDER ZACH FILKINS DREW BROWN EDDIE FISHER and BRENT KUTZLE",
     ("Apologize: OneRepublic", "Ryan Tedder")),
    ("Wer nur den lieben Gott lässt walten (Choral) BWV 691", "J. S. BachBWV 691",
     ("Wer nur den lieben Gott lässt walten (Choral)", "Бах")),
    ("Justin Bieber - Intentions feat Quavo", "Justin Bieber feat Quavo", ("Intentions", "Justin Bieber")),
    ("Live is life", "Ewald Pfleger Opus", ("Live is life", "Ewald Pfleger")),
    ("Elementary Studies (op 176) Etude 1 by Jean Baptiste Duvernoy", "Jean-Baptiste Duvernoy c. 1802 c. 1880",
     ("Elementary Studies Etude 1", "Jean-Baptiste Duvernoy")),
    ("Simple Gifts duet for Soprano & Cello", "Joseph Brackett Jr. 1848", ("Simple Gifts duet", "Joseph Brackett Jr")),
    ("When I Fall in Love", "Lyrics: Edward Heyman Music: Victor Young", ("When I Fall in Love", "Victor Young")),
    ("We Are Number One", "LazyTown", ("We Are Number One", "LazyTown")),
    ("The Skye boat song (Outlander theme song)", "Bear McCreary",
     ("The Skye boat song (Outlander theme song)", "Bear McCreary")),
    ("Fate/Stay Night: Unlimited Blade Works - Brave Shine (OP1)", "Music by AimerOrch. by Fantasy Sheets",
     ("Fate/Stay Night: Unlimited Blade Works: Brave Shine", "Aimer")),
    ("Comfort ye comfort ye my people - Samuel Babcock", "D MajorSamuel Babcock 1795",
     ("Comfort ye comfort ye my people", "Samuel Babcock")),
    ("O Come O Come Emmanuel", "R.", ("O Come O Come Emmanuel", "")),
    ("this is gospel // panic! at the disco", "panic! at the disco caitlin ryan",
     ("this is gospel: panic! at the disco", "")),
    ("Sonata 2 (HWV 360)", "HWV 360", ("Sonata 2", "")),
    ("Santa Claus is comin' to town", "J. Fred Coots/ Haven Gillespie/Max Schmidt",
     ("Santa Claus is comin' to town", "J. Fred Coots")),
    ("Angry Birds Theme - Piano", "Music by: ARI PULKINNENArrangement: LOLA BLAZES",
     ("Angry Birds Theme", "Ari Pulkinnen")),
    ("Pokemon Theme Song", "Music By: T.LOEFFLER And J.SIEGLER", ("Pokemon Theme Song", "T. Loeffler and J. Siegler")),
    ("Seven Bridges Road",
     "Original by The Eagles Rendition by Home Free Arranged by Mitchell Lazarow Adopted to SATB by Frank Wilke",
     ("Seven Bridges Road", "Home Free")),
    ("Swordland [Theister's Arr.]", "Arr. : Theister Comp. : Yuki Kajiura", ("Swordland", "Yuki Kajiura")),
    ("Dainel Cooper. JaW.073", "...For A Country Dance", ("Dainel Cooper", "")),
    ("Lost Boy - Ruth B", "Original Artist: Ruth B Transcriber : HiddenGrey", ("Lost Boy", "Ruth B")),
    ("One Piece OP14 Fight Together", "Composer : Nao'ymt Piano Arr. : Theishter Transcribed by JthePianoPlayer",
     ("One Piece Fight Together", "Nao'ymt")),
    ("No Time To Die by Billie Eilish James Bond", "Notation cover by Keys of Fate",
     ("No Time To Die by Billie Eilish James Bond", "")),
    ("Hurt - As performed by Johnny Cash", "As played by Johnny Cash", ("Hurt", "")),
    ("Wake Up Get Up Get Out There!", "Shoji Meguro trans. Brandon Douglas",
     ("Wake Up Get Up Get Out There!", "Shoji Meguro")),
    ("Evolution of Music (A Capella w. lyrics) by Pentatonix", "Revision Pedro Gonzalez",
     ("Evolution of Music by Pentatonix", "")),
    ("Knee Socks", "Alex Turner Adaptação: V.Silver", ("Knee Socks", "Alex Turner")),
    ("Eternal Harvest", "Bearbeitung M. Bertram", ("Eternal Harvest", "")),
    ("Reconciliation", "Jeremy Zuckerman Edited by iWheatley", ("Reconciliation", "Jeremy Zuckerman")),
    ("A Lover's Concerto", "Sandy Linzer and Denny Randell sung by The Toys in 1965",
     ("A Lover's Concerto", "Sandy Linzer and Denny Randell")),
    ("Santa Lucia", "обр. А. Горчакової", ("Santa Lucia", "")),
    ("The Wassail Song", "Traditional Harmonized by Sir John Stainer", ("The Wassail Song", "")),
    ("Let me Hear - Solo Piano",
     "Original artists: Fear and Loathing in Las VegasArranged by F.B. Piano AnimeTranscribed by VenomousRose",
     ("Let me Hear", "Fear and Loathing in Las Vegas")),
    ("10000 Reasons Matt Redman", "Arranged By David HarrisWritten by Matt Redman and Jonas Myrin",
     ("10000 Reasons", "Matt Redman and Jonas Myrin")),
    ("Jij bent de Liefde", "Guus Meeuwis / Maan", ("Jij bent de Liefde", "Guus Meeuwis, Maan")),
    ("La Paloma", "Sebastián de Iradier y Salaverri - versión de Francisco Tárrega", ("La Paloma", "Таррега")),
    ("Greensleeves", "HENRY VIII", ("Greensleeves", "Henry VIII")),
    ("Nokia Arabic", "Nokia", ("Nokia Arabic", "")),
    ("National Anthem", "National Anthem", ("National Anthem", "")),
    ("Transcribed by John Layton - Dance of the Honey Bee", "Transcribed by John Layton",
     ("Dance of the Honey Bee", "")),
    ("as played by Matt Brown - Hickory Jack", "as played by Matt Brown", ("Hickory Jack", "")),
]

#: Имя автора в названии не повторяется.
NAMES_OUT = [
    ("Watermelon Sugar by Harry Styles for Piano with Lyrics", "Arranged by Cameron McMahon",
     ("Watermelon Sugar", "Harry Styles")),
    ("Falling by Harry Styles", "Harry Styles", ("Falling", "Harry Styles")),
    ("Clocks Coldplay", "Coldplay", ("Clocks", "Coldplay")),
    ("Lithium - Nirvana", "Nirvana", ("Lithium", "Nirvana")),
    ("Lay Me Down-Sam Smith", "Sam Smith", ("Lay Me Down", "Sam Smith")),
    ("Broken Home-5 Seconds of Summer", "5 Seconds of Summer", ("Broken Home", "5 Seconds of Summer")),
    ("TrumpetsJason Derulo", "Composed by Jason DeruloArranged by William Lindner", ("Trumpets", "Jason Derulo")),
    ("Lied - Louis Vierne", "comp. Louis Viernearr. Twenty Two Sevenths", ("Lied", "Louis Vierne")),
    ("Olivia Rodrigo - All I Want", "Olivia RodrigoHigh School Musical the Musical the Series",
     ("All I Want", "Olivia Rodrigo")),
    ("Vierne Organ Symphony No. 1 Part VI - Final", "Louis Vierne",
     ("Organ Symphony No. 1 Part VI: Final", "Louis Vierne")),
    ("Poulenc Improvisation No. 15 (Hommage à Edith Piaf) Piano solo", "Francis Poulenc",
     ("Improvisation No. 15 (Hommage à Edith Piaf)", "Francis Poulenc")),
    ("Scarlatti D. Keyboard Sonata in B minor K.87", "Domenico Scarlatti", ("Keyboard Sonata in B minor", "Скарлатти")),
    ("Air orchestral suite nº3 Johan Sebastian Bach", "Johann S. Bach", ("Air orchestral suite nº3", "Бах")),
    ("Sullivan Arthur The Lost Chord", "ARTHUR SULLIVAN", ("The Lost Chord", "Arthur Sullivan")),
    ("Gounod O Divine Redeemer for SATB Chorus", "Charles Gounod", ("O Divine Redeemer", "Гуно")),
    ("Franck Piano Trio", "César-Auguste-Jean-Guillaume-Hubert Franck", ("Piano Trio", "Франк")),
    ("Mozart -Oboe Quartet _K370/368b", "Mozart", ("Oboe Quartet", "Моцарт")),
    ("Joseph Haydn - String quartet - Op. 76 no.5 in D major - Movement I", "Joseph Haydn",
     ("String quartet: in D major: Movement I", "Гайдн")),
    ("Adagio for Strings - Barber for Brass Ensemble", "SAMUEL BARBER Op. 11Arr. JACOB WROBEL",
     ("Adagio for Strings", "Samuel Barber")),
    ("Schubert/Liszt - Ständchen", "Franz Schubert", ("Ständchen", "Шуберт")),
    ("Rêverie :Debussy", "Debussy", ("Rêverie", "Дебюсси")),
    ("Rondino on a Theme by Beethoven by Fritz Kreisler", "Fritz Kreisler",
     ("Rondino on a Theme by Beethoven", "Fritz Kreisler")),
    ("Rachmaninoff Variation 24 on a Theme of Paganini (Arr. for 2 pianos)", "Sergei Rachmaninoff",
     ("Variation 24 on a Theme of Paganini", "Рахманинов")),
    ("Gotye ft Kimbra - Somebody That I Used To Know", "", ("Gotye: Somebody That I Used To Know", "")),
    ("Stay by Rihanna ft Mikky Ekko - Flute", "Rihanna", ("Stay", "Rihanna")),
    ("White Winter Hymnal Pentatonix", "Pentatonix cover", ("White Winter Hymnal", "Pentatonix")),
    ("Beauty And The Beast Alan Menken", "Alan Menken Transposed by Kintori", ("Beauty And The Beast", "Alan Menken")),
    ("Alphabet de Mozart", "W.A. Mozart", ("Alphabet", "Моцарт")),
    ("Pianoflage Roy Bargy 1922", "Roy Bargy", ("Pianoflage", "Roy Bargy")),
    ("Love Story (Francis Lai) Easy/Beginner", "Francis Lai", ("Love Story Easy/Beginner", "Francis Lai")),
    ("Ave Maria (Arcadelt) SATB", "Jacques Arcadelt", ("Ave Maria", "Jacques Arcadelt")),
    ("Cold Cold Man- Saint Motel", "Arr.Lombardo Guido", ("Cold Cold Man: Saint Motel", "")),
    ("Smells Like Teen Spirit -The Gallows-", "Kurt Cobain", ("Smells Like Teen Spirit: The Gallows", "Kurt Cobain")),
    ("Schubert's Serenade Piano Solo", "Franz Schubert", ("Serenade", "Шуберт")),
    ("Stand By Me (Ben E King)", "Words and Music by BEN E KING JERRY LEIBER and MIKE STOLLER",
     ("Stand By Me", "Ben E King Jerry Leiber and Mike Stoller")),
    ("Homecoming- Kanye", "Kanye West", ("Homecoming", "Kanye West")),
    ("Joaquín Turina - Guitar Sonata", "Joaquín Turina Pérez (1882 - 1949)", ("Guitar Sonata", "Joaquín Turina Pérez")),
    ("Initial D 5th Stage - The Top", "Initial D", ("5th Stage: The Top", "Initial D")),
    ("Erwin's Charge (tooth-i: / APETITAN) - Attack on Titan", "By Hiroyuki SawanoArr: Torby Brand",
     ("Erwin's Charge: Apetitan: Attack on Titan", "Hiroyuki Sawano")),
]

#: Композитор назван только в названии: в поле — тот, кто делал ноты. Посвящение — не автор.
NAMED_IN_TITLE = [
    ("Canon in D by Pachelbel", "Joshua Wang", ("Canon in D", "Пахельбель")),
    ("Bach Cello Suite no. 1 - Prelude - Piano", "Arr: Konstantina Chorianopoulou",
     ("Cello Suite no. 1: Prelude", "Бах")),
    ("G. Rossini - Largo al Factotum (The Barber of Seville)", "Sam Rahbari",
     ("Largo al Factotum (The Barber of Seville)", "Россини")),
    ("Wedding March (Mendelssohn) - Piano", "FelixMendelssohn-Bartholdy", ("Wedding March", "Мендельсон")),
    ("Homage to Chopin", "Matias", ("Homage to Chopin", "Matias")),
]

#: «Название - имя» в обоих полях (2679 партитур, больше всего — хоры): имя полнее в названии.
SIGNED_TWICE = [
    ("Te Joseph celebrent - Oreste Ravanello", "Te Joseph celebrent - Ravanello",
     ("Te Joseph celebrent", "Oreste Ravanello")),
    ("Ecco mormorar l'onde - Claudio Monteverdi", "Ecco mormorar l'onde - Monteverdi",
     ("Ecco mormorar l'onde", "Монтеверди")),
    ("Panis Angelicus - Claudio Casciolini", "Panis angelicus - Casciolini", ("Panis Angelicus", "Claudio Casciolini")),
    ("Will you buy a fine dog? - Thomas Morley", "Will you buy a fine dog? - Morley",
     ("Will you buy a fine dog?", "Thomas Morley")),
    ("Heiligste Nacht - Johann Michael Haydn", "Heiligste Nacht - Haydn M", ("Heiligste Nacht", "Гайдн")),
    ("Riu riu chiu - Mateo Flecha el Viejo", "Riu riu chiu - Flecha", ("Riu riu chiu", "Mateo Flecha el Viejo")),
    ("Adeste Fideles - Anonymous (Traditional)", "Adeste fideles - Webbe", ("Adeste Fideles", "Webbe")),
    ("Traditional music - Old Molly Hare", "Traditional - based on Fairy Dance (Celtic tune)", ("Old Molly Hare", "")),
    ("Hallelujah - Ludwig van Beethoven", "Hallelujah (Mount of Olives) - Beethoven", ("Hallelujah", "Бетховен")),
    ("Messe de Minuit pour Noël - Marc-Antoine Charpentier", "Kyrie (Messe de minuit) - Charpentier",
     ("Messe de Minuit pour Noël", "Marc-Antoine Charpentier")),
    ("Schumann - Album for the Young Op. 68 No. 13 May Lovely May", "Schumann - Op. 68 No. 13",
     ("Album for the Young May Lovely May", "Шуман")),
    ("Saint-Saens: Le Cygne (Violin)", "Saint-Saens", ("Le Cygne", "Сен-Санс")),
    ("Crown Him with many crowns - Joseph Barnby", "Crown Him with many crowns- Barnby",
     ("Crown Him with many crowns", "Joseph Barnby")),
]

#: Имя автора и есть название или его часть.
NAMES_KEPT = [
    ("Beethoven Virus", "Original Composer:BeethovenArranged by James Kan", ("Beethoven Virus", "Бетховен")),
    ("Green Skies", "Anthony Green", ("Green Skies", "Anthony Green")),
    ("Magic Bakery Waltz", "Magic Bakery", ("Magic Bakery Waltz", "Magic Bakery")),
    ("1492 Vangelis Quartet", "Vangelis", ("1492 Vangelis Quartet", "Vangelis")),
    ("TheFatRat Prelude", "By: TheFatRat Arrnaged By: Nathan S.", ("TheFatRat Prelude", "TheFatRat")),
    ("Turlough Carolan - Carolan's Concerto", "Turlough Carolan", ("Carolan's Concerto", "Turlough Carolan")),
    ("Pachelbel's Canon",
     "Johann Pachelbel(1653 - 1706)arr. David Adrian GervasioEdited by: Taesung Hwang Taejin Hwang",
     ("Pachelbel's Canon", "Пахельбель")),
    ("Ri Jeong Hyeok's Piano", "Ri Jeong Hyeok", ("Ri Jeong Hyeok's Piano", "Ri Jeong Hyeok")),
    ("Joachim Andersen Étude op. 30 no 1", "Joachim Andersen", ("Joachim Andersen Étude", "Joachim Andersen")),
    ("moments of morricone", "Ennio Morricone", ("moments of morricone", "Морриконе")),
    ("Tribute to Astor Piazzolla", "Astor Piazzolla", ("Tribute to Astor Piazzolla", "Пьяццолла")),
    ("Variations on Holst's Thaxted", "Dekkadeci", ("Variations on Holst's Thaxted", "Dekkadeci")),
    ("Pop Looks Bach", "Sam Fonteyn arr. R Battrum", ("Pop Looks Bach", "Sam Fonteyn")),
    ("Chopin", "Frédéric Chopin", ("Chopin", "Шопен")),
    ("BWV 1003", "Johann Sebastian Bach", ("BWV 1003", "Бах")),
    ("Joseph - Etienne Nicolas Méhul", "Etienne Nicolas Méhul", ("Joseph", "Etienne Nicolas Méhul")),
]

#: Номера каталогов и сборников, скобки-ремарки, номер в списке — прочь; скобки со смыслом остаются.
NUMBERS = [
    ("Prelude I in C major BWV 846 - Well Tempered Clavier [First Book]", "Johann Sebastian Bach (1685 - 1750)",
     ("Prelude I in C major: Well Tempered Clavier", "Бах")),
    ("Czerny - School Of Velocity - Op. 299 No. 1", "Carl Czerny Op. 299", ("School Of Velocity", "Черни")),
    ("Piano Sonata No. 16 (K 545) Allegro by W.A. Mozart", "W.A. Mozart", ("Piano Sonata No. 16 Allegro", "Моцарт")),
    ("Scarlatti Sonate en mi majeur K531-L430", "Domenico Scarlatti", ("Sonate en mi majeur", "Скарлатти")),
    ("HWV56N10 Behold darkness shall cover the earth", "Handel George F.",
     ("Behold darkness shall cover the earth", "Гендель")),
    ("W. A. Mozart Minuet in G Major K1e.", "W. A. Mozart", ("Minuet in G Major", "Моцарт")),
    ("Alla turca (Rondo K.331 - Mozart)", "W. A. Mozart", ("Alla turca", "Моцарт")),
    ("Nocturne (F.Chopin Op.9. No.1)", "F.ChopinOp.9 No.1", ("Nocturne", "Шопен")),
    ("Nocturne No.20 in C-Sharp minor B.49", "Frédéric Chopin", ("Nocturne No.20 in C-Sharp minor", "Шопен")),
    ("Brahms Intermezzo Op. 118 No. 2 (A Major) [unedited]", "Johannes Brahms", ("Intermezzo", "Брамс")),
    ("Overture Zu Tannhäuser (R.Wagner - F.Liszt)", "FRANZ LISZT", ("Overture Zu Tannhäuser", "Лист")),
    ("BWV 801: Sinfonia XV (A = 415 Hz)", "J. S. Bach", ("Sinfonia XV", "Бах")),
    ("Bache bene venies (Istu vinum", "Anonymous", ("Bache bene venies", "")),
    ("1. Prologue", "George Stiles Anthony Drewe", ("Prologue", "George Stiles Anthony Drewe")),
    ("Jazz Me BluesThe", "Tom Delaney 1921", ("The Jazz Me Blues", "Tom Delaney")),
    ("Highwayman The. JJo5.028", "Misc tunes", ("The Highwayman", "")),
    ("Say something (A great big world feat Christina Aguilera)", "A Great Big World",
     ("Say something", "A Great Big World")),
    ("What a Wonderful World (as played by Terrance Shider)", "Louis Armstrong",
     ("What a Wonderful World", "Louis Armstrong")),
    ("Yiruma - River Flows In You - arranged by Rousseau", "YIRUMA", ("River Flows In You", "Yiruma")),
    ("Lost Woods (Viola)", "J. Maxwell", ("Lost Woods", "J. Maxwell")),
    ("The Polar Express (Melody Only)", "Arranged By: Ryan Berberek", ("The Polar Express", "")),
    ("Lazy Afternoons (Kingdom Hearts II) [Piano]", "Yoko Shimomura (Arr. Steffanie Skiles)",
     ("Lazy Afternoons (Kingdom Hearts II)", "Yoko Shimomura")),
    ("UNDERTALE: ASGORE (BERGENTRÜCKUNG / ASGORE)", "COMPOSED BY TOBY FOX",
     ("Undertale: Asgore (Bergentrückung, Asgore)", "Toby Fox")),
    ("(They long to be)Close to you", "The Carpenters", ("They long to be Close to you", "The Carpenters")),
    ("Beethoven (Eroica) Symphony No. 3 in E-flat Major (1st movement) Piano solo", "Ludwig van Beethoven",
     ("Eroica Symphony No. 3 in E-flat Major (1st movement)", "Бетховен")),
    ("Canon In D Major P.37 Pachelbel", "Johann Pachelbel(1653 - 1706)", ("Canon In D Major", "Пахельбель")),
    ("Menuet in G major (BWV Anh. 114)", "J.S. Bach (1685-1750)Christian Petzold (1677-1733)",
     ("Menuet in G major", "Бах")),
    ("Haydn: Sonata in G Major HOB.XVI:8", "Joseph Haydn", ("Sonata in G Major", "Гайдн")),
    ("Caprice No. 24", "Niccolò Paganini", ("Caprice No. 24", "Паганини")),
    ("The End of the World v1.1", "Skeeter Davis", ("The End of the World", "Skeeter Davis")),
    ("Un Moto di Gioja (K.579 G Major)", "W.A. Mozart", ("Un Moto di Gioja", "Моцарт")),
    ("The Internationale (1937)", "Music by Pierre Degeyter", ("The Internationale", "Pierre Degeyter")),
    ("Bourrée in E minor (Lute suite)(v2)", "BWV 996", ("Bourrée in E minor (Lute suite)", "")),
    ("W.A. Mozart - Rondo in F K. 15hh", "W.A. Mozart", ("Rondo in F", "Моцарт")),
    ("J.S. Bach: English Suite No.2 In A Minor BWV 807 - 1. Prelude", "Johann Sebastian Bach",
     ("English Suite No.2 In A Minor: 1. Prelude", "Бах")),
    ("Clarinet Concerto in A major K.622 - 1st movement Allegro", "Wolfgang Amadeus Mozart",
     ("Clarinet Concerto in A major: 1st movement Allegro", "Моцарт")),
    ("Венгерский танец №5", "И. Брамс", ("Венгерский танец №5", "Брамс")),
    ("Symphony No.5. (L.v.Beethoven.Op.67.- F.Liszt)", "L.van.BeethovenOp.67.Bearbeitung von Franz Liszt.",
     ("Symphony No.5", "Бетховен")),
    ("Moonlight Sonata Piano Sonate op.27-2 Mondschein 1st mov.", "beethoven",
     ("Moonlight Sonata Piano Sonate Mondschein 1st mov", "Бетховен")),
    ("Henry Purcell - Twas Within a Furlong of Edinborough Town. WCD3/1.037", "Henry Purcell",
     ("Twas Within a Furlong of Edinborough Town", "Пёрселл")),
    ("Waltz. JMT.016 A", "Misc tunes", ("Waltz", "")),
    ("Merry Lasses. Ru2.024 The.", "Misc tunes", ("The Merry Lasses", "")),
    ("Hessian Waltz. LW.100The", "Misc tunes", ("The Hessian Waltz", "")),
    ("Carnival Of Venice. WHL.[012]", "Misc tunes", ("Carnival Of Venice", "")),
    ("Lord Nelson. WHL.[131", "Misc tunes", ("Lord Nelson", "")),
    ("March in the Occasional Oratorio(Melody). BC.48a", "G.F.Handel1746",
     ("March in the Occasional Oratorio", "Гендель")),
    ("Frédéric Chopin - Waltz in A minor B. 150", "Frédéric Chopin", ("Waltz in A minor", "Шопен")),
    ("Etude N. 45", "G. Copprasch", ("Etude N. 45", "G. Copprasch")),
]

#: Состав и вид нот в конце названия.
TAILS_OUT = [
    ("Besame Mucho - Piano/Vocal & Leadsheet", "Consuelo Velazquez", ("Besame Mucho", "Consuelo Velazquez")),
    ("Rockin Around The Christmas Tree Leadsheet", "Brenda Lee", ("Rockin Around The Christmas Tree", "Brenda Lee")),
    ("As the Deer Piano", "Martin Nystrom", ("As the Deer", "Martin Nystrom")),
    ("You Raise Me Up for a String Quartet", "Composer", ("You Raise Me Up", "")),
    ("Radioactive by Imagine Dragons Arrangement for Vocals and Piano", "Imagine Dragons",
     ("Radioactive", "Imagine Dragons")),
    ("Air On G String for Violin and Piano", "Composed by. J.S. Bach Arranged by Banuwarsa",
     ("Air On G String", "Бах")),
    ("Happy Birthday for Trumpet with fingering", "Misc Traditional", ("Happy Birthday", "")),
    ("Undertale: Undertale (Piano)", "Toby Fox Arranged by Stoh", ("Undertale", "Toby Fox")),
    ("Traditional music - The Rocky Road to Dublin", "Traditional", ("The Rocky Road to Dublin", "")),
    ("Adagio for Strings (satb sax. quartet)", "Sameul Barber Op. 11 Arr. Sean DeHaven",
     ("Adagio for Strings", "Sameul Barber")),
    ("Galway (Celtic tunes)", "Misc tunes", ("Galway", "")),
    ("Undertale - Spider Dance (Two Pianos)", "Composed by Toby Fox Arranged by Manel Návola",
     ("Undertale: Spider Dance", "Toby Fox")),
    ("Swan Lake Cello and Piano", "Pyotr Ilyich Tchaikovsky arr. by Jacob Solis", ("Swan Lake", "Чайковский")),
    ("Nocturne No. 20 in C minor for Violin", "Frédéric Chopin", ("Nocturne No. 20 in C minor", "Шопен")),
]

#: Те же слова, но это название.
TAILS_KEPT = [
    ("Take It Easy", "Misc tunes", ("Take It Easy", "")),
    ("The Easy Winners", "Scott Joplin", ("The Easy Winners", "Джоплин")),
    ("8 Flutes and a Piccolo", "", ("8 Flutes and a Piccolo", "")),
    ("Six Duets for Violin and Viola", "F. A. Hoffmeister", ("Six Duets for Violin and Viola", "F. A. Hoffmeister")),
    ("Cleopatra Had A Jazz Band", "Jack Coogan & Jimmy Morgan - 1917",
     ("Cleopatra Had A Jazz Band", "Jack Coogan & Jimmy Morgan")),
    ("Guns For Hands", "Arranged by Molly Brooks", ("Guns For Hands", "")),
    ("BWV 1013 Partita in A minor for solo flute", "J. S. Bach", ("Partita in A minor for solo flute", "Бах")),
    ("Sampha - (No One Knows Me) Like The Piano", "Produced By Rodaidh McDonald & Sampha",
     ("No One Knows Me Like The Piano", "Rodaidh McDonald & Sampha")),
    ("Rimsky-Korsakov Harmonic Exercises Altered Chords (1)", "Examples by Rimsky-Korsakov",
     ("Harmonic Exercises Altered Chords (1)", "Римский-Корсаков")),
    ("Running in the 90's Cello Cover", "Doghis", ("Running in the 90's Cello Cover", "Doghis")),
    ("All Star but it's for a brass quartet", "Smash Mouth", ("All Star but it's for a brass quartet", "Smash Mouth")),
    ("Hell Piano", "", ("Hell Piano", "")),
    ("Christmas Piano", "", ("Christmas Piano", "")),
    ("Everlong piano", "", ("Everlong piano", "")),
]

#: Заглавные буквы и длина.
CASE = [
    ("SOS", "Wesley Steenbergen", ("SOS", "Wesley Steenbergen")),
    ("A TROSSOS Y MOSSOS", "VICENT NACHERJOANVI VAÑO", ("A Trossos y Mossos", "Vicent Nacherjoanvi Vaño")),
    ("323 - LEVANTAI VOSSOS OLHOS", "Harpa Cristã", ("323: Levantai Vossos Olhos", "Harpa Cristã")),
    ("A Selection of Patriotic Songs & Pieces for Concert or Marching Band", "Misc",
     ("A Selection of Patriotic Songs & Pieces for Concert", "")),
    ("Franz Liszt: Grandes études de Paganini No.3 in G-sharp minor La Campanella", "Niccolò Paganini / Franz Liszt",
     ("Grandes études de Paganini No.3 in G-sharp minor", "Паганини")),
    ("Isabella's Lullaby (The Promised Neverland) Emotional Anime on Piano Vol. 2", "By Takahiro ObataArr: Torby Brand",
     ("Isabella's Lullaby Emotional Anime on Piano Vol. 2", "Takahiro Obata")),
    ("Code Geass ED1 -- Yuukyou Seishunka -- A Song for a Chivalreous Youth", "Ali Project",
     ("Code Geass ED1: Yuukyou Seishunka", "Ali Project")),
]

ROWS = [
    *HEARD, *TEXT, *AUTHORS, *NAMES_OUT, *NAMED_IN_TITLE, *SIGNED_TWICE, *NAMES_KEPT, *NUMBERS, *TAILS_OUT,
    *TAILS_KEPT, *CASE,
]


@pytest.mark.parametrize("title, composer, spoken", ROWS)
def test_spoken_title(title, composer, spoken):
    assert spoken_title(title, composer) == spoken


@pytest.mark.parametrize("field, author", FIELDS)
def test_author_name(field, author):
    assert author_name(field) == author


@pytest.mark.parametrize("title, composer", [row[:2] for row in ROWS])
def test_what_is_said_is_short_whole_and_never_empty(title, composer):
    """Голос не обрывается на скобке и не молчит, фраза помещается."""
    spoken, author = spoken_title(title, composer)
    assert spoken and len(spoken) <= kn.SPOKEN_TITLE_MAX and len(author) <= kn.SPOKEN_AUTHOR_MAX
    assert spoken.count("(") == spoken.count(")") and (spoken + author).isprintable()


@pytest.mark.parametrize("title", ["", None, "?", ":)"])
def test_a_piece_without_a_name_is_said_so(title):
    assert spoken_title(title, "Misc tunes") == (kn.SPOKEN_UNTITLED, "")


def test_the_limit_cuts_by_words():
    title = "Sonata " + " ".join(f"Movement{k}" for k in range(20))
    short, _author = spoken_title(title, limit=30)
    assert short == "Sonata Movement0 Movement1"
    assert title.startswith(spoken_title(title)[0]) and len(spoken_title(title)[0]) <= kn.SPOKEN_TITLE_MAX


@pytest.mark.parametrize("broken, whole", [
    ("Dvo\xc5\x99\xc3\xa1k", "Dvořák"),  # пара UTF-8, прочитанная как latin-1
    ("caf\xc3\xa9", "café"),
    ("Su\xcc\xdfmayr", "Sußmayr"),  # байт продолжения потерян в самих данных: обломок прочь
    ("Dvořák", "Dvořák"),
    ("NÃO", "NÃO"),  # после заглавной «Ã» — буква
    (None, ""),
])
def test_fix_mojibake(broken, whole):
    assert fix_mojibake(broken) == whole


def test_known_authors_are_said_in_russian_once():
    """Имена поиска (``COMPOSER_RU``) и имена только для речи (``AUTHOR_RU``) не спорят."""
    assert kn.AUTHOR_RU.keys().isdisjoint(kn.COMPOSER_RU)
    assert all(word == word.lower() and word.isalpha() for word in kn.AUTHOR_RU)
