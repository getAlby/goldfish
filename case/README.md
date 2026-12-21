# Case

Printed case for the Waveshare RP2350-Touch-LCD-2, modelled in
[gcad](https://github.com/v0l/gcad). Outside: 37.1 × 58.7 × 16.9 mm, 18 mm with the glass on.

![Case](renders/case.png)

No screws or other parts besides a printed card tray (see TF card). The cover glass sits on top of the case, flush with
its outline; the LCD and PCB behind it drop into a pocket in the rim. The
board's four M2 standoffs press into sockets in the posts, where crush ribs
(`rw`) grip them.

## Files

- `parts/case.gcad`: the case
- `parts/tray.gcad`: the TF card tray
- `parts/board.gcad`: stand-in model of the board, camera and card, for fit checks
- `stateless-signer.gasm`: case + board + tray, with an interference check
- `exports/`: STL for printing, STEP of the whole assembly.
- `renders/`: engineering views from gcad

```bash
gcad check stateless-signer.gasm                 # fit check
gcad export parts/case.gcad exports/case.stl
gcad export parts/tray.gcad exports/tray.stl
```

## Printing

Flat on its back, no supports. PLA works. The long walls beside the LCD/PCB pocket are only 0.75 mm thick.
How hard the standoffs grip depends on the print; tune `rw` after a test fit.

## Where the dimensions come from

From Waveshare's [outline drawing](https://www.waveshare.com/img/devkit/RP2350-Touch-LCD-2/RP2350-Touch-LCD-2-details-size.jpg):
glass 37.1 × 58.8 (measured 58.7, `gh`) R2.6 × 1.1, PCB 35 × 48.2, M2 standoffs on 29 × 42.2, 7.2 from
glass front to PCB back, 9.7 to the standoff ends, buttons 18.9 apart.

Measured off the photos in that drawing, good to about 0.3 mm:

- The LCD body behind the glass is about as long as the PCB (48 mm). Its
  width isn't given; the model assumes 35, the PCB's.
- The standoffs are round, 3.36 mm across (measured with calipers, `sock`).
- The standoffs end 8.9 mm behind the glass (measured; the drawing gives 8.6).
  Only the glass on the rim sets the height: the posts stop `lift` short of
  the PCB and the sockets run `deep` past the standoff ends.

- Header pins end 8.64 mm behind the PCB (standard 2.54 mm header). The case
  leaves 9.2 (`hdr`).
- The PCB sits centred on the glass along its length (`oy`). The photos
  suggested 0.3 toward the USB end; a print with that hung the glass 0.5 mm
  past the case at the USB end. A print at 0.2 away from it hung the glass
  about 0.2 mm past the far end.
- Where the PCB sits along the glass varies between boards: one measured
  0.2 mm toward the USB end, Waveshare's photos show 0.3 to 0.4 mm toward the
  far end. With 0.3 mm at the ends of the pocket, a board of the second kind
  landed on the pocket's far edge, held the glass up at that end and was
  pressed down on the screen, which damaged the LCD (issue #308). So the pocket
  leaves 0.8 mm at each end (`lc`). At the USB end the socket cover (`bk`)
  still stops 0.3 mm from the PCB.
- The USB-C socket ends about 3.7 mm inside the outer wall, so the plug's
  shell has to pass through the wall. A block behind the end wall, up to the
  glass and ending at the socket's face (`port`), turns the opening into a
  closed 13.6 × 8.6 mm tunnel up to the socket (`usbw`, `usbb`, `usbt`, `pd`
  long), about 1 mm round a measured 11.7 × 6.4 plug body, so the inside of
  the case doesn't show through it.
  A first print at 12.6 × 6.4 only took the plug with force: FDM holes come
  out undersize.
- The display's flex cable loops round the end of the LCD module at the USB
  end, from the glass to about 3.9 mm behind it: about 23.5 mm wide, sticking
  out about 0.9 mm past the PCB edge (`fw`, `fd`, `fb` in `board.gcad`,
  measured off Waveshare's drawing against the 35 mm PCB and the socket). A
  print with the USB block reaching to 0.3 mm from the PCB at full height
  dented it and lifted the glass at that end. So the block ends at the
  socket's face down to 0.3 mm below the cable (`cvt`, the tunnel's top), and
  below that a cover reaches to 0.3 mm from the PCB (`bk`), round the socket
  with an opening its shape (`sockway`, `hw`, `hr`), open upward for the
  socket to pass while the board goes in.
- BOOT and RST stay closed in. Unplugging resets, and the firmware restarts
  into the bootloader from its home screen, so they're only needed for the
  first flash, with the board out of the case. A printed flexing button in
  the end wall was tried and snapped: printed on its back, it bent across
  the layer lines.

## Camera

OV5640 module, 21 mm type, from the module's outline drawing: base
8.5 × 8.5 ±0.2, lens barrel Ø6 standing 1.19 above it, 5.03 tall overall,
9 mm of free flex between the base and the contact strip.

The module is not glued or taped: plugged in, it rests on the TF card slot on
the back of the board, and the length of its ribbon sets where it is, not the
case. As the board is pressed in, the frame on the case floor guides it over
the hole. Measured on an assembled board: centred
side to side (`camx`), its far edge 35.1 mm from the front of the USB-C
socket, and the front of the lens 15.05 mm behind the glass. Along the
length, a print with the camera 5.5 mm from the centre showed the lens 1 mm
toward the USB end, so `camy` is 4.5. That leaves the lens 1.35 mm above the case floor, looking through a 5 mm hole
(`lens`) countersunk to 7.8 mm on the outside so the floor stays out of the
picture. The hole is narrower than the Ø6 barrel, so from outside you see the
lens and not the module around it; it still clears a 75° lens by about 6° (estimated, not yet printed)
with the module ±0.25 mm off centre in its frame. A collar round the hole (Ø7.5, 1.05 tall) carries the 5 mm bore up to 0.3 mm
short of the lens, so there is no gap between lens and floor to see into. A square frame on the floor (`camw`, with crush ribs `rib`)
still surrounds the lens.

Not checked: that the module in the Waveshare -C bundle (flex marked
`DC-5M21-5640`) matches this drawing.

## TF card

The TF slot is on the back of the board under the camera, its mouth facing the
far end (away from USB-C). It is shorter than a card: an inserted card sticks out
over the RP2350 and ends about 18 mm from the board's centre, 6 mm short of the
PCB edge and about 11 mm inside the case, its outer face 2.78 mm off the PCB
(measured on a board, `cz`), so 1.78 mm between it and the PCB. Read off
Waveshare's photos against the 29 mm standoff spacing, good to about 0.5 mm;
`card` in `board.gcad` is the part that sticks out.

No finger reaches it there, so the card rides in a printed tray (`tray.gcad`),
and a funnel through the far end wall (`funnel`, `fy`..`fm`) leads the tray to
the slot: from the bottom of a 22.8 × 3.8 mm pocket in the end wall that takes the
tray's grip (`tailpocket`, 3.2 mm deep, `pk`), its floor rising as it narrows to
17.6 × 2.55 mm at card height (`fm`, `ft`..`fz`) about 1 mm past the end of an
inserted card (`fy`). Its roof stays 0.9 mm under the PCB, so the wall still
holds the glass rim; it is cut through a block on the floor (`funnelblock`)
whose top is 0.5 mm under the PCB, under only silkscreen on the board. From
there a shelf at the funnel's floor height (`shelf`, from `sy`), with rails
beside the tray up to `rt`, carries the card on to the slot's mouth, so it can't
droop under it; the shelf stops 0.55 mm short of the camera and is open on top,
where the RP2350 is. The first print had the card and tray stuck at every step,
so the path is generous rather than snug: 0.3 mm round the tray in the slot, 0.4
mm round the grip in its pocket, because FDM prints holes and slots small.

The card's outline is from Phison's microSD 3.0 datasheet (PSFUSDxxxxCxxx,
figure 5-1): 11 × 15 mm, 1.0 mm thick at the back, with a 1.2 mm notch about
0.8 mm deep in one long edge, 7.9 to 9.1 mm from the contacts (`ny0`, `ny1`).
The slot takes the card contacts toward the PCB (checked on a board), which
puts the notch on the +x side.

The tray is a closed frame round the card's last 7.5 mm: two rails 2.6 mm wide
and 2.1 mm high, a 1.2 mm bar across the screen side at the front and the end
bar at the back, so there are no free fingers to break off (the second print's
1.3 mm open rails were flimsy). A 0.4 mm lip on the screen side runs its whole
length (`l`), about 0.3 mm over the card's edges, and one on its back covers
the last 1.5 mm (`lb`). The card has 0.3 mm of room each side (`gx`) and 0.15
mm above and below (`gc`); a print with none did not take it. At the card's
measured height the screen-side lip stays about 0.3 mm clear of the RP2350. A
tooth on the +x rail (`tooth`) sits in the card's notch, so pulling the tray
pulls the card; the end bar pushes it in. To load it, hold the tray back side
up, slide the card's end (contacts down) under the back lip and press the card
into the frame, onto the tooth. A 12 mm strip, as thick as the tray, runs from
the end bar out through the funnel to a grip outside the wall: push the grip
until it clicks into the case, pull it to take the card out (the slot holds the
card by friction; it has no eject spring). The tray is flat on its screen side,
where the rails, strip and grip all end at one face: print it that side down,
so every part starts on the bed and the engraved grip faces up. Sliced with the
Ender-3 V2 profile at 0.20 mm it takes about 9 minutes.

The grip is the goldfish mark's tail (`marketing/mascot/goldfish-mark.svg`): one
solid 2.8 mm plate (`fin`, `tt`), flush with the strip on the screen side, with
0.15 mm rounded edges. Its six modules sit on a 6.8 mm pitch (`p`), the case
back's pitch and columns, 0.9 of a
cell like the mark's, outlined by 0.6 mm grooves 0.4 mm deep just inside their
edges in its back face (`pixel0`..`pixel5`, `gw`). The outline runs exactly 1.2
mm from each module (`pd`, 1.05 mm flat and the 0.15 mm rounding), and 1.0 mm
from the wall to the first row. So its corners follow the modules' corners at
2.56 mm, the necks to the tips are where those arcs cross (about 1.8 mm wide,
2.8 mm thick), and the sharp points where they meet are rounded 0.3 mm. The
outline's lines and arcs are worked out from those numbers; change the pitch or
the padding and they need working out again. The tail's root carries on 2.66
mm into the case (`fy0`), and with the card in it sits that deep in the end
wall's pocket, 0.4 mm clear all round, so the case carries the tail rather than
the strip; the pocket is 0.5 mm deeper than that, for tolerance. Two detents
hold it there and make it click: rounded ridges 0.2 mm proud of the pocket's
floor either side of the strip (`clickridge`, on the floor because the case
prints on its back and the roof is a bridge), and matching grooves across the
grip's back in the part hidden in the case. Sliding in, the grip rides over the
ridges and the strip bends 0.2 mm, then they drop into the grooves with the
card seated; the pocket has room above the grip for that (`pt`).

The back carries the goldfish mark from `marketing/mascot/goldfish-mark.svg`
in its own proportions, head and body: the tail's three columns don't fit in
the case's length, so the tray's grip is the tail. Its eye is centred on the
camera lens, the lens hole standing in for the finder's centre. One SVG unit is
`lu`, 0.68 mm (6.8 mm pitch): as large as fits with the eye on the lens, so
the body reaches to about 1 mm from the far end and the tail on the tray sits
only about 1.4 mm further out than in the mark (the end wall has to sit
between them); about 1.9 mm padding to the sides. Each module and the eye ring is outlined by a
0.6 mm wide, 0.4 mm deep groove just inside its edge (`logo0`..`logo16`, `lw`,
`ed`), so the module faces print flat on the bed and only the narrow grooves
bridge.

The third print (with the tail at 6.75 mm and no mark on the back) worked on one board, printed in PLA and tried
through a copy of the case with a window cut in its back to watch the card.
