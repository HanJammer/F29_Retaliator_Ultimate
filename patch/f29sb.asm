;-----------------------------------------------------------------------
; F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
;-----------------------------------------------------------------------
; Sound Blaster driver for F29 Retaliator (DOS). VER=1: X.EXE of 19.03.1991,
; VER=2: X.EXE of 05.04.1991 (720K floppy and Ocean CD).
;
; This code is appended to the game's sound overlay (RETAL.00 resource 15)
; and assembled at the end of the original overlay. The game enters the
; overlay with "lcall [0xFC14]", AH = function; the overlay prologue saves
; DS, BX, BP, ES, CX, SI, DI and flags, sets DS = ES = CS, BH = 0, DF = 0
; and jumps through a word table (O_TABLE). The build script points the
; AH=06h entry (music device init at start, shutdown at exit) at on_dev.
; When on_dev finds a Sound Blaster (220h, DMA 1, IRQ detected) it hooks
; the effect functions; without a card the game keeps its own PC speaker
; code and nothing else changes.
;
; The original speaker effect engine keeps running: it decides when effects
; start, stop and change pitch. Only the speaker gate stays closed. Every
; 2 ms (IRQ0; v1 AH=0Dh, v2 the effect part of AH=04h) on_tick reads both effect channels and drives four
; mixer voices: one continuous voice per channel (loops, engine, tones) and
; two voices for one-shot samples. Effects without a sample play as square
; waves at the speaker's frequency.
;
; The mixer runs in the SB interrupt: 8-bit mono, MIX_RATE Hz, single-cycle
; DMA blocks of MIX_N bytes, double buffered (works on DSP 1.x and 2.0).
;
; Sample data, the effect map and the sample table are filled in by the
; build script (patch/build.py); no game data is in this file. Samples
; that do not fit in the overlay's segment (the end-of-mission sounds) are
; in \RETAL\F29U.SND: on_dev reads it at start into the paragraphs after
; the overlay (the build script makes the overlay's memory block that much
; bigger). Without the file those effects keep the square wave.

bits 16
cpu 286

%ifndef VER
%define VER 1
%endif
%ifndef BASE
%if VER == 1
%define BASE 1EA0h
%else
%define BASE 1F20h
%endif
%endif

SB_BASE   equ 220h
MIX_RATE  equ 10000
MIX_N     equ 128
TC        equ 256 - 1000000 / MIX_RATE
TONE_VOL  equ 40                ; square wave level (sample volume scale)
NFX       equ 32                ; effects 0..31
MAX_SMP   equ 32
NV        equ 4                 ; voices: 0, 1 = channels, 2, 3 = one-shots

; original overlay (the build script checks these)
%if VER == 1                            ; X.EXE 19.03.1991, overlay 7839 B
O_TABLE   equ 0C5Eh             ; dispatch table, word per AH
O_DEV     equ 040Ch             ; AH=06h
O_TICK    equ 0C8Ch             ; AH=0Dh: effect tick
O_STOPALL equ 0D0Ah             ; AH=0Eh
O_START   equ 0C92h             ; AH=0Fh, 10h: AL = effect, DL = channel
O_STATUS  equ 0E16h             ; AH=11h, 12h: DL = channel -> AL, DX
O_D88     equ 0D88h             ; channel step: DI = channel -> DX = divisor
O_SPKON   equ 0D30h             ; opens the speaker gate
O_CHAN    equ 0E5Ch             ; dw channel 0, channel 1 records
O_GATE    equ 0E62h             ; byte: sound on (AH=14h)
C_PITCH   equ 12h               ; word: pitch offset (AH=15h)
AH_TICK   equ 0Dh
AH_STOP   equ 0Eh
AH_START  equ 0Fh               ; and 10h
AH_STAT   equ 11h               ; and 12h
%else                                   ; X.EXE 05.04.1991 (720K, CD), 7957 B
O_TABLE   equ 0B5Ch
O_DEV     equ 0324h             ; AH=06h
O_TICK    equ 0C91h             ; effect tick, called from AH=04h (0x00D2)
O_TICKC   equ 00D2h             ; that call
O_STOPALL equ 0C3Bh             ; AH=05h
O_START   equ 0B7Ah             ; AH=08h
O_STATUS  equ 0DC7h             ; AH=09h, 0Ah
O_D88     equ 0D39h
O_SPKON   equ 0C86h
O_CHAN    equ 0E11h
O_GATE    equ 0BA2h             ; AH=0Ch
O_DEVF    equ 016Ah             ; 1 << music device; bit 4 (AdLib) also
                                ; sends the effects to OPL2 channels 0-1
C_PITCH   equ 14h               ; AH=0Dh
AH_STOP   equ 05h
AH_START  equ 08h
AH_STAT   equ 09h               ; and 0Ah
%endif

; channel record (original engine)
C_MASK    equ 0                 ; word: bit in the active mask
C_FX      equ 2                 ; byte: effect, 0 = idle

; voice
V_KIND    equ 0                 ; 0 = off, 1 = sample, 2 = square wave
V_VOL     equ 1                 ; 0..127
V_SEG     equ 2
V_POS     equ 4                 ; sample offset / square wave phase
V_END     equ 6
V_LOOP    equ 8                 ; loop start, 0 = one-shot
V_STEP    equ 10                ; 8.8 per output sample (square: 0.16)
V_FRAC    equ 12
V_FX      equ 13                ; effect number
V_FLAG    equ 14
V_SMP     equ 15                ; sample number (1-based)
V_GEN     equ 16                ; bumped on every (re)start or stop
V_CH      equ 17                ; channel that started it
V_KMUL    equ 18
V_SIZE    equ 20

; effect map entry (filled by the build script)
F_SMP     equ 0                 ; sample number, 0 = square wave
F_VOL     equ 1
F_FLAG    equ 2
F_KMUL    equ 3                 ; engine: step = (FD * KMUL) >> 8
F_STEP    equ 4                 ; 8.8 step at the sample's own rate
F_SIZE    equ 8
FL_HOLD   equ 1                 ; status reports the effect until the sample ends
FL_ENG    equ 2                 ; pitch follows AH=15h: FD = 34Ch - (P >> 4)

; sample table entry (filled by the build script)
S_START   equ 0
S_END     equ 2
S_LOOP    equ 4                 ; 0 = one-shot
S_PARA    equ 6                 ; paragraphs added to CS
S_SIZE    equ 8

        org BASE

; read by the build script
hdr:    db "F29U"
        dw 2                    ; header version
        dw on_dev
        dw fx_map, NFX, F_SIZE
        dw smp_tab, MAX_SMP, S_SIZE
        dw data_end
        dw MIX_RATE
        dw bank                 ; since header version 2

;-----------------------------------------------------------------------
; AH=06h: music device. AL != 0 at start (IF = 0), AL = 0 at exit.
;-----------------------------------------------------------------------
on_dev:
        mov [dev_al], al
        call O_DEV
        cmp byte [dev_al], 0
        je .go
        pushf
        pusha
        sti                                 ; DOS file I/O, as in the game
        call bank_load
        popa
        popf
.go:    pushf
        pusha
        cli
        cmp byte [dev_al], 0
        je .off
        call sb_init
        jmp short .x
.off:   call sb_done
.x:     popa
        popf
        ret

;-----------------------------------------------------------------------
; AH=0Dh: 500 Hz tick from IRQ0 (IF = 0). Runs the original channel step
; for both channels without touching the PIT, then updates the voices.
;-----------------------------------------------------------------------
on_tick:
        push dx
        xor bx, bx
        mov di, [O_CHAN]
        mov dx, 8
        cmp [di+C_FX], bl
        je .a
        call O_D88
.a:     mov [divs], dx
        xor bx, bx
        mov di, [O_CHAN+2]
        mov dx, 8
        cmp [di+C_FX], bl
        je .b
        call O_D88
.b:     mov [divs+2], dx
        call vupdate
        pop dx
        ret

;-----------------------------------------------------------------------
; AH=0Fh/10h: start effect AL on channel DL (AL = 0 stops the channel).
;-----------------------------------------------------------------------
on_start:
        pushf
        cli
        push dx
        call O_START
        pop bx
        and bx, 1
        mov byte [retrig+bx], 1
        popf
        ret

;-----------------------------------------------------------------------
; AH=0Eh: stop everything.
;-----------------------------------------------------------------------
on_stopall:
        call O_STOPALL
        pushf
        cli
        mov bx, voices
.l:     mov byte [bx+V_KIND], 0
        inc byte [bx+V_GEN]
        add bx, V_SIZE
        cmp bx, voices + NV * V_SIZE
        jb .l
        mov word [last], 0
        mov word [retrig], 0
        popf
        ret

;-----------------------------------------------------------------------
; AH=11h/12h: channel status. An effect flagged FL_HOLD stays reported
; until its one-shot sample ends (the game waits for it, 0xF7E8).
;-----------------------------------------------------------------------
on_status:
        push dx
        call O_STATUS
        pop bx
        or al, al
        jnz .r
        pushf
        cli
        and bx, 1
        mov di, voices + 2 * V_SIZE
        mov cx, 2
.l:     cmp byte [di+V_KIND], 1
        jne .n
        test byte [di+V_FLAG], FL_HOLD
        jz .n
        cmp [di+V_CH], bl
        jne .n
        mov al, [di+V_FX]
        shl bx, 1
        mov bx, [O_CHAN+bx]
        or dx, [bx+C_MASK]
        jmp short .x
.n:     add di, V_SIZE
        loop .l
.x:     popf
.r:     ret

;-----------------------------------------------------------------------
; Voice control (IF = 0, DS = CS)
;-----------------------------------------------------------------------
vupdate:
        xor si, si
.ch:    mov [t_ch], si
        mov bx, si
        shl bx, 1
        mov di, [O_CHAN+bx]
        mov al, [di+C_FX]
        xor ah, ah
        xchg ah, [retrig+si]
        mov bx, si
        imul bx, bx, V_SIZE
        add bx, voices
        mov [t_fx], al
        cmp al, [last+si]
        je .same
        mov [last+si], al
        mov byte [t_chg], 1
        call start_fx
        jmp short .upd
.same:  or ah, ah
        jz .upd
        or al, al
        jz .upd
        mov byte [t_chg], 0
        call start_fx
.upd:   mov si, [t_ch]
        mov bx, si
        imul bx, bx, V_SIZE
        add bx, voices
        call track
        mov si, [t_ch]
        inc si
        cmp si, 2
        jb .ch
        ret

; [t_fx] = effect, [t_ch] = channel, [t_chg] = 1 if the channel changed
; (0: the same effect was started again), BX = the channel's voice
start_fx:
        mov al, [t_fx]
        or al, al
        jz .stop
        cmp al, NFX
        jae .tone
        xor ah, ah
        shl ax, 3
        add ax, fx_map
        mov di, ax
        mov al, [di+F_SMP]
        or al, al
        jz .tone
        dec al
        xor ah, ah
        shl ax, 3
        add ax, smp_tab
        mov si, ax
        cmp word [si+S_LOOP], 0
        je .one
        cmp byte [t_chg], 0                 ; loop started again: keep it
        je .r
        cmp byte [bx+V_KIND], 1
        jne .new
        mov al, [di+F_SMP]
        cmp al, [bx+V_SMP]
        jne .new
        jmp set_par                         ; same loop, other effect (view)
.new:   jmp voice_load
.one:   cmp byte [t_chg], 0
        je .pool
        mov byte [bx+V_KIND], 0             ; the channel's old sound ends
        inc byte [bx+V_GEN]
.pool:  call pool_pick
        jmp voice_load
.tone:  cmp byte [t_chg], 0
        je .r
        mov byte [bx+V_KIND], 2
        mov byte [bx+V_VOL], 0
        mov word [bx+V_POS], 0
        mov byte [bx+V_FLAG], 0
        mov al, [t_fx]
        mov [bx+V_FX], al
        inc byte [bx+V_GEN]
        ret
.stop:  mov byte [bx+V_KIND], 0
        inc byte [bx+V_GEN]
.r:     ret

; -> BX = one-shot voice: one playing the same effect, else a free one,
; else the two in turn
pool_pick:
        mov al, [t_fx]
        mov bx, voices + 2 * V_SIZE
        mov cx, 2
.a:     cmp byte [bx+V_KIND], 1
        jne .na
        cmp [bx+V_FX], al
        je .r
.na:    add bx, V_SIZE
        loop .a
        mov bx, voices + 2 * V_SIZE
        cmp byte [bx+V_KIND], 0
        je .r
        add bx, V_SIZE
        cmp byte [bx+V_KIND], 0
        je .r
        xor byte [pool_t], 1
        mov bx, voices + 2 * V_SIZE
        cmp byte [pool_t], 0
        je .r
        add bx, V_SIZE
.r:     ret

; BX = voice, SI = sample entry, DI = effect entry
voice_load:
        mov byte [bx+V_KIND], 0
        mov ax, cs
        add ax, [si+S_PARA]
        mov [bx+V_SEG], ax
        mov ax, [si+S_START]
        mov [bx+V_POS], ax
        mov ax, [si+S_END]
        mov [bx+V_END], ax
        mov ax, [si+S_LOOP]
        mov [bx+V_LOOP], ax
        mov byte [bx+V_FRAC], 0
        mov al, [di+F_SMP]
        mov [bx+V_SMP], al
        mov al, [t_ch]
        mov [bx+V_CH], al
        inc byte [bx+V_GEN]
        call set_par
        mov byte [bx+V_KIND], 1
        ret

set_par:
        mov al, [di+F_VOL]
        mov [bx+V_VOL], al
        mov al, [di+F_FLAG]
        mov [bx+V_FLAG], al
        mov al, [di+F_KMUL]
        mov [bx+V_KMUL], al
        mov ax, [di+F_STEP]
        mov [bx+V_STEP], ax
        mov al, [t_fx]
        mov [bx+V_FX], al
        ret

; BX = the channel's voice: engine pitch and square wave frequency
track:
        mov al, [bx+V_KIND]
        cmp al, 2
        je .sq
        cmp al, 1
        jne .r
        test byte [bx+V_FLAG], FL_ENG
        jz .r
        mov si, [t_ch]
        shl si, 1
        mov di, [O_CHAN+si]
        mov ax, [di+C_PITCH]
        shr ax, 4
        mov dx, 34Ch
        sub dx, ax
        jb .lo
        cmp dx, 40h
        jae .fd
.lo:    mov dx, 40h
.fd:    mov ax, dx
        mov dl, [bx+V_KMUL]
        xor dh, dh
        mul dx
        mov al, ah
        mov ah, dl
        mov [bx+V_STEP], ax
.r:     ret
.sq:    mov si, [t_ch]
        shl si, 1
        mov cx, [divs+si]
        cmp cx, 80h                         ; 8 = silent; above 9.3 kHz too
        jb .mute
        mov dx, 0077h                       ; 1193182 * 65536 / MIX_RATE
        mov ax, 5231h
        div cx
        mov [bx+V_STEP], ax
        mov byte [bx+V_VOL], TONE_VOL
        ret
.mute:  mov byte [bx+V_VOL], 0
        ret

;-----------------------------------------------------------------------
; Sound Blaster
;-----------------------------------------------------------------------
; once: reset, speaker on, rate, DMA buffers, IRQ, hooks (IF = 0)
sb_init:
        cmp byte [sb_st], 0
        jne .r
        mov byte [sb_st], 0FFh
        mov dx, SB_BASE + 6
        mov al, 1
        out dx, al
        mov cx, 40
.d:     in al, dx
        loop .d
        xor al, al
        out dx, al
        mov dx, SB_BASE + 0Eh
        mov cx, 2000
.w:     in al, dx
        test al, 80h
        jnz .rd
        loop .w
        ret
.rd:    mov dx, SB_BASE + 0Ah
        in al, dx
        cmp al, 0AAh
        jne .r
        mov ah, 0D1h
        call dsp_w
        mov ah, 40h
        call dsp_w
        mov ah, TC
        call dsp_w
        call buf_setup
        call irq_detect
        or al, al
        jz .r
        call irq_hook
%if VER == 1
        mov word [O_TABLE + 2 * AH_TICK], on_tick
        mov word [O_TABLE + 2 * AH_START + 2], on_start
%else
        mov word [O_TICKC + 1], on_tick - (O_TICKC + 3)
        mov al, [O_DEVF]
        mov [devf], al
        and byte [O_DEVF], 0EFh             ; effects: speaker logic, our voices
%endif
        mov word [O_TABLE + 2 * AH_STOP], on_stopall
        mov word [O_TABLE + 2 * AH_START], on_start
        mov word [O_TABLE + 2 * AH_STAT], on_status
        mov word [O_TABLE + 2 * AH_STAT + 2], on_status
        mov byte [O_SPKON], 0C3h            ; ret: the speaker gate stays shut
        mov byte [sb_on], 1
        mov byte [sb_st], 1
        mov bx, [b_lin0]
        mov cx, MIX_N
        call dma_play
        mov byte [nextb], 1
%ifdef TESTFX
        mov byte [t_fx], TESTFX                 ; test build: one effect at start
        mov word [t_ch], 1
        mov byte [t_chg], 1
        mov bx, voices + V_SIZE
        call start_fx
%endif
.r:     ret

; Reads F29U.SND into the paragraphs after the overlay (once, DS = CS).
; Any error (no file, short read, other checksum): the effects whose
; samples live there lose them and play the square wave as before.
bank_load:
        cmp byte [bank_st], 0
        jne .r
        mov byte [bank_st], 1
        mov cx, [bank_len]
        jcxz .r
        mov dx, bank_name
        mov ax, 3D00h
        int 21h
        jc .fail
        mov bx, ax
        push ds
        mov ax, cs
        add ax, [bank_para]
        mov ds, ax
        xor dx, dx
        mov ah, 3Fh
        int 21h
        pop ds
        pushf
        push ax
        mov ah, 3Eh
        int 21h
        pop ax
        popf
        jc .fail
        cmp ax, [bank_len]
        jne .fail
        push ds
        mov cx, ax
        mov ax, cs
        add ax, [bank_para]
        mov ds, ax
        xor si, si
        xor dx, dx
        xor ah, ah
.sum:   lodsb
        add dx, ax
        loop .sum
        pop ds
        cmp dx, [bank_sum]
        jne .fail
        mov byte [bank_st], 2
.r:     ret
.fail:  mov di, fx_map
        mov cx, NFX
.f:     mov al, [di+F_SMP]
        or al, al
        jz .n
        dec al
        xor ah, ah
        shl ax, 3
        mov si, ax
        cmp word [si+smp_tab+S_PARA], 0
        je .n
        mov byte [di+F_SMP], 0
.n:     add di, F_SIZE
        loop .f
        ret

; at exit (IF = 0)
sb_done:
        cmp byte [sb_on], 1
        jne .r
        mov byte [sb_on], 0
        mov ah, 0D0h
        call dsp_w
        mov al, 5
        out 0Ah, al
        call irq_unhook
        mov ah, 0D3h
        call dsp_w
%if VER == 1
        mov word [O_TABLE + 2 * AH_TICK], O_TICK
        mov word [O_TABLE + 2 * AH_START + 2], O_START
%else
        mov word [O_TICKC + 1], O_TICK - (O_TICKC + 3)
        mov al, [devf]
        mov [O_DEVF], al
%endif
        mov word [O_TABLE + 2 * AH_STOP], O_STOPALL
        mov word [O_TABLE + 2 * AH_START], O_START
        mov word [O_TABLE + 2 * AH_STAT], O_STATUS
        mov word [O_TABLE + 2 * AH_STAT + 2], O_STATUS
        mov byte [O_SPKON], 0E4h
.r:     ret

; AH -> DSP. A real DSP 1.x/2.0 ignores commands for ~110 ms after D1h/D3h,
; so the wait is long (up to 4 x 65536 status reads). Keeps all but AL.
dsp_w:
        push cx
        push dx
        push bx
        mov dx, SB_BASE + 0Ch
        mov bx, 4
.l:     xor cx, cx
.w:     in al, dx
        test al, 80h
        jz .o
        loop .w
        dec bx
        jnz .l
.o:     mov al, ah
        out dx, al
        pop bx
        pop dx
        pop cx
        ret

; Two MIX_N buffers inside dma_area that do not cross a 64 KB DMA page.
buf_setup:
        mov ax, cs
        mov dx, ax
        shl ax, 4
        shr dx, 12
        add ax, dma_area
        adc dx, 0
        mov cx, ax
        neg cx                              ; bytes to the next 64 KB page
        jz .s0
        cmp cx, 2 * MIX_N
        ja .s0
        mov si, 2 * MIX_N
        jmp short .s1
.s0:    xor si, si
.s1:    add ax, si
        adc dx, 0
        mov [b_lin0], ax
        mov [b_page], dl
        add ax, MIX_N
        mov [b_lin1], ax
        lea ax, [si+dma_area]
        mov [b_off0], ax
        mov di, ax
        add ax, MIX_N
        mov [b_off1], ax
        push cs
        pop es
        mov cx, 2 * MIX_N
        mov al, 80h
        rep stosb
        ret

; BX = linear address (low word, page in b_page), CX = length
dma_play:
        mov al, 5
        out 0Ah, al                         ; mask channel 1
        xor al, al
        out 0Ch, al
        mov al, 49h                         ; single, read from memory, channel 1
        out 0Bh, al
        mov ax, bx
        out 02h, al
        mov al, ah
        out 02h, al
        mov al, [b_page]
        out 83h, al
        mov ax, cx
        dec ax
        out 03h, al
        mov al, ah
        out 03h, al
        mov al, 1
        out 0Ah, al
        dec cx
        mov ah, 14h
        call dsp_w
        mov ah, cl
        call dsp_w
        mov ah, ch
        call dsp_w
        ret

; Plays one byte and watches the PIC request lines 3, 5, 7, 9, 10.
; -> AL = IRQ (0 = none). IF must be 0.
irq_detect:
        push bx
        push si
        in al, 21h
        mov ah, al
        or al, 0A8h
        out 21h, al
        in al, 0A1h
        push ax                             ; AH = master mask, AL = slave
        or al, 06h
        out 0A1h, al
        call .irr
        not ax
        and ax, 06A8h
        mov si, ax                          ; lines not already up
        mov bx, [b_lin0]
        mov cx, 1
        call dma_play
        xor cx, cx
.p:     call .irr
        and ax, si
        loopz .p
        xchg ax, bx
        mov dx, SB_BASE + 0Eh
        in al, dx                           ; DSP acknowledge: the line drops
        xor cx, cx
.dn:    call .irr                           ; wait until it has, so no stray
        test ax, bx                         ; request reaches an old handler
        loopnz .dn
        pop ax
        out 0A1h, al
        mov al, ah
        out 21h, al
        xor ax, ax
        or bx, bx
        jz .x
.s:     shr bx, 1
        jc .x
        inc ax
        jmp short .s
.x:     pop si
        pop bx
        ret
.irr:                                       ; AL = master IRR, AH = slave
        mov al, 0Ah
        out 0A0h, al
        jmp short $+2                       ; I/O recovery time on an AT
        in al, 0A0h
        mov ah, al
        mov al, 0Ah
        out 20h, al
        jmp short $+2
        in al, 20h
        ret

; AL = IRQ: vector, mask (IF = 0)
irq_hook:
        mov cl, al
        and cl, 7
        mov ah, 1
        shl ah, cl
        mov [sb_bit], ah
        mov dx, 21h
        add al, 8
        cmp al, 10h
        jb .m
        add al, 60h                         ; IRQ 8-15: vectors 70h-77h
        mov dl, 0A1h
        push ax
        in al, 21h
        and al, 0FBh                        ; cascade line on the master
        out 21h, al
        pop ax
.m:     mov [sb_pic], dx
        xor ah, ah
        shl ax, 2
        mov [sb_vec], ax
        push es
        xor bx, bx
        mov es, bx
        mov bx, ax
        mov ax, [es:bx]
        mov [old_vec], ax
        mov ax, [es:bx+2]
        mov [old_vec+2], ax
        mov word [es:bx], mix_isr
        mov [es:bx+2], cs
        pop es
        in al, dx
        mov [old_mask], al
        mov ah, [sb_bit]
        not ah
        and al, ah
        out dx, al
        ret

; old mask bit and vector back (IF = 0)
irq_unhook:
        mov dx, [sb_pic]
        in al, dx
        mov ah, [sb_bit]
        mov bl, ah
        not ah
        and al, ah
        and bl, [old_mask]
        or al, bl
        out dx, al
        push es
        xor ax, ax
        mov es, ax
        mov bx, [sb_vec]
        mov ax, [old_vec]
        mov [es:bx], ax
        mov ax, [old_vec+2]
        mov [es:bx+2], ax
        pop es
        ret

eoi:
        mov al, 20h
        cmp byte [sb_vec+1], 0
        je .m
        out 0A0h, al
.m:     out 20h, al
        ret

;-----------------------------------------------------------------------
; SB interrupt: start the ready buffer, then mix the other one with
; interrupts on (the 500 Hz tick may run in between; voices carry a
; generation number so the mixer never writes back over a restart).
;-----------------------------------------------------------------------
mix_isr:
        pusha
        push ds
        push es
        push cs
        pop ds
        cld
        mov dx, SB_BASE + 0Eh
        in al, dx                           ; DSP acknowledge
        cmp byte [sb_on], 0
        je .e
        mov al, [nextb]
        xor byte [nextb], 1
        mov bx, [b_lin0]
        mov di, [b_off1]
        or al, al
        jz .p
        mov bx, [b_lin1]
        mov di, [b_off0]
.p:     mov cx, MIX_N
        push di
        call dma_play
        call eoi
        sti
        pop di
        call mix_fill
        jmp short .x
.e:     call eoi
.x:     pop es
        pop ds
        popa
        iret

; DI = DMA buffer to fill
mix_fill:
        push di
        push cs
        pop es
        mov di, mixw
        mov cx, MIX_N
        xor ax, ax
        rep stosw
        mov bx, voices
.v:     cli
        mov al, [bx+V_KIND]
        cmp al, 1
        je .smp
        cmp al, 2
        je .sq
        sti
.n:     add bx, V_SIZE
        cmp bx, voices + NV * V_SIZE
        jb .v
        sti
        pop di
        push cs
        pop es
        mov si, mixw
        mov cx, MIX_N
        cmp byte [O_GATE], 0
        je .mute
.f:     lodsw
        sar ax, 7
        cmp ax, 127
        jg .hi
        cmp ax, -128
        jl .lo
.s:     xor al, 80h
        stosb
        loop .f
        ret
.hi:    mov al, 127
        jmp short .s
.lo:    mov al, -128
        jmp short .s
.mute:  mov al, 80h
        rep stosb
        ret
.smp:   call mix_smp
        jmp short .n
.sq:    call mix_sq
        jmp short .n

; BX = voice (IF = 0 on entry, kept); adds the voice into mixw
mix_smp:
        push bx
        mov al, [bx+V_GEN]
        mov [m_gen], al
        mov [m_v], bx
        mov ax, [bx+V_LOOP]
        mov [m_loop], ax
        mov es, [bx+V_SEG]
        mov si, [bx+V_POS]
        mov dl, [bx+V_FRAC]
        mov ax, [bx+V_STEP]
        mov dh, al
        mov al, ah
        xor ah, ah
        mov bp, ax
        mov ch, [bx+V_VOL]
        mov bx, [bx+V_END]
        sti
        mov di, mixw
        mov cl, MIX_N
.l:     mov al, [es:si]
        imul ch
        add [di], ax
        add di, 2
        add dl, dh
        adc si, bp
        cmp si, bx
        jae .w
.c:     dec cl
        jnz .l
        cli
        mov bx, [m_v]
        mov al, [m_gen]
        cmp al, [bx+V_GEN]
        jne .x
        mov [bx+V_POS], si
        mov [bx+V_FRAC], dl
.x:     pop bx
        ret
.w:     mov ax, [m_loop]
        or ax, ax
        jz .e
        sub si, bx
        add si, ax
        jmp short .c
.e:     cli
        mov bx, [m_v]
        mov al, [m_gen]
        cmp al, [bx+V_GEN]
        jne .x
        mov byte [bx+V_KIND], 0
        jmp short .x

; BX = voice: square wave, V_POS = phase, V_STEP = phase step
mix_sq:
        push bx
        mov al, [bx+V_GEN]
        mov [m_gen], al
        mov [m_v], bx
        mov si, [bx+V_POS]
        mov dx, [bx+V_STEP]
        mov al, [bx+V_VOL]
        xor ah, ah
        shl ax, 7
        mov bp, ax
        sti
        or bp, bp
        jz .d
        mov di, mixw
        mov cx, MIX_N
.l:     add si, dx
        mov ax, bp
        jns .p
        neg ax
.p:     add [di], ax
        add di, 2
        loop .l
.d:     cli
        mov bx, [m_v]
        mov al, [m_gen]
        cmp al, [bx+V_GEN]
        jne .x
        mov [bx+V_POS], si
.x:     pop bx
        ret

;-----------------------------------------------------------------------
; Data
;-----------------------------------------------------------------------
dev_al:   db 0
bank_st:  db 0                  ; 0 = not read, 1 = failed / none, 2 = loaded
bank_name: db "\RETAL\F29U.SND", 0
devf:     db 0                     ; v2: saved O_DEVF
sb_st:    db 0                  ; 0 = not checked, 1 = running, FFh = none
sb_on:    db 0
sb_bit:   db 0
old_mask: db 0
nextb:    db 0
b_page:   db 0
pool_t:   db 0
t_fx:     db 0
t_chg:    db 0
m_gen:    db 0
          align 2
bank:                           ; filled by the build script
bank_len:  dw 0                 ; bytes of F29U.SND, 0 = no file
bank_para: dw 0                 ; its paragraph after CS
bank_sum:  dw 0                 ; 16-bit sum of its bytes
sb_pic:   dw 21h
sb_vec:   dw 0
old_vec:  dw 0, 0
b_lin0:   dw 0
b_lin1:   dw 0
b_off0:   dw 0
b_off1:   dw 0
t_ch:     dw 0
m_v:      dw 0
m_loop:   dw 0
divs:     dw 8, 8
last:     db 0, 0
retrig:   db 0, 0
voices:   times NV * V_SIZE db 0
fx_map:   times NFX * F_SIZE db 0
smp_tab:  times MAX_SMP * S_SIZE db 0
mixw:     times MIX_N dw 0
dma_area: times 4 * MIX_N db 0
data_end:
