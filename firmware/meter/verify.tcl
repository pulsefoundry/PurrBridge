# Check the host and target bytes without using the MCU for a checksum.
proc compare_image {file addr} {
    set n [file size $file]
    if {$n < 64 || $n > 12288} {error "invalid host size"}
    set dest "sram-readback.bin"
    dump_image $dest $addr $n
    set f [open $file rb]
    set host [read $f]
    close $f
    set f [open $dest rb]
    set target [read $f]
    close $f
    if {[file size $dest] != $n || $host ne $target} {error "SRAM image mismatch"}
    echo "Verified $n SRAM bytes"
}
