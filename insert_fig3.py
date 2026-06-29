"""Insert Fig 3 after Fig 2 in build_ieee_clean.py"""
with open('build_ieee_clean.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find the line with fig8_hotzone_map (which is Fig 2 in Arch section)
target_idx = None
for i, line in enumerate(lines):
    if 'fig8_hotzone_map' in line:
        target_idx = i
        break

if target_idx is None:
    print("ERROR: fig8_hotzone_map not found")
else:
    print(f"Found fig8_hotzone_map at line {target_idx + 1}")
    # Find end of this add_fig block (closing paren line)
    end_idx = target_idx
    for j in range(target_idx, min(target_idx + 8, len(lines))):
        if 'num=2' in lines[j] and 'width=Cm' in lines[j]:
            end_idx = j
            break
    print(f"Block ends at line {end_idx + 1}: {lines[end_idx].strip()}")

    # Insert Fig 3 block after the closing line
    fig3_block = [
        '\n',
        "add_fig('figures/fig3_merged_crime_signal_map.png',\n",
        "        'Crime signal density comparison. Left: Static KDE over 1,259 Karnataka Police FIR records (2023). '\n",
        "        'Right: Merged KDE over 1,513 signals \u2014 FIR (static) + 233 RSS-stream events + '\n",
        "        '21 LLM-extracted live RSS events (stars) geocoded via Mistral-7B. '\n",
        "        'Live events in z11 (Central) corroborate the FIR hotspot; eastern events (z02/z12) '\n",
        "        'represent near-real-time risk updates absent from the static dataset.',\n",
        "        num=3, width=Cm(8.5))\n",
    ]

    new_lines = lines[:end_idx + 1] + fig3_block + lines[end_idx + 1:]

    with open('build_ieee_clean.py', 'w', encoding='utf-8') as f:
        f.writelines(new_lines)

    print("DONE - Fig 3 inserted at line", end_idx + 2)
