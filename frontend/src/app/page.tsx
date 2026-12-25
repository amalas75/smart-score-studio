"use client";

import React, { useEffect, useRef, useState } from "react";
import { OpenSheetMusicDisplay } from "opensheetmusicdisplay";
import * as Tone from "tone";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "https://smart-score-studio.onrender.com";

type SolfegeMode = "none" | "movable" | "fixed";
type AccompanimentStyle = "none" | "arpeggio" | "chord";

const ALL_PARTS = ["Soprano", "Alto", "Tenor", "Bass"] as const;

const GUITAR_CHORD_SHAPES: Record<
  string,
  { frets: (number | "x")[]; fingers: string; baseFret?: number }
> = {
  C: { frets: ["x", 3, 2, 0, 1, 0], fingers: "x 3 2 0 1 0" },
  Cm: { frets: ["x", 3, 5, 5, 4, 3], fingers: "x 1 3 4 2 1", baseFret: 3 },
  "C#": { frets: ["x", 4, 6, 6, 6, 4], fingers: "x 1 3 3 3 1", baseFret: 4 },
  Db: { frets: ["x", 4, 6, 6, 6, 4], fingers: "x 1 3 3 3 1", baseFret: 4 },
  "C#m": { frets: ["x", 4, 6, 6, 5, 4], fingers: "x 1 3 4 2 1", baseFret: 4 },
  Dbm: { frets: ["x", 4, 6, 6, 5, 4], fingers: "x 1 3 4 2 1", baseFret: 4 },
  D: { frets: ["x", "x", 0, 2, 3, 2], fingers: "x x 0 1 3 2" },
  Dm: { frets: ["x", "x", 0, 2, 3, 1], fingers: "x x 0 2 3 1" },
  "D#": { frets: ["x", 6, 8, 8, 8, 6], fingers: "x 1 3 3 3 1", baseFret: 6 },
  Eb: { frets: ["x", 6, 8, 8, 8, 6], fingers: "x 1 3 3 3 1", baseFret: 6 },
  "D#m": { frets: ["x", 6, 8, 8, 7, 6], fingers: "x 1 3 4 2 1", baseFret: 6 },
  Ebm: { frets: ["x", 6, 8, 8, 7, 6], fingers: "x 1 3 4 2 1", baseFret: 6 },
  E: { frets: [0, 2, 2, 1, 0, 0], fingers: "0 2 3 1 0 0" },
  Em: { frets: [0, 2, 2, 0, 0, 0], fingers: "0 2 3 0 0 0" },
  F: { frets: [1, 3, 3, 2, 1, 1], fingers: "1 3 4 2 1 1", baseFret: 1 },
  Fm: { frets: [1, 3, 3, 1, 1, 1], fingers: "1 3 4 1 1 1", baseFret: 1 },
  "F#": { frets: [2, 4, 4, 3, 2, 2], fingers: "1 3 4 2 1 1", baseFret: 2 },
  Gb: { frets: [2, 4, 4, 3, 2, 2], fingers: "1 3 4 2 1 1", baseFret: 2 },
  "F#m": { frets: [2, 4, 4, 2, 2, 2], fingers: "1 3 4 1 1 1", baseFret: 2 },
  Gbm: { frets: [2, 4, 4, 2, 2, 2], fingers: "1 3 4 1 1 1", baseFret: 2 },
  G: { frets: [3, 2, 0, 0, 0, 3], fingers: "2 1 0 0 0 3" },
  Gm: { frets: [3, 5, 5, 3, 3, 3], fingers: "1 3 4 1 1 1", baseFret: 3 },
  "G#": { frets: [4, 6, 6, 5, 4, 4], fingers: "1 3 4 2 1 1", baseFret: 4 },
  Ab: { frets: [4, 6, 6, 5, 4, 4], fingers: "1 3 4 2 1 1", baseFret: 4 },
  "G#m": { frets: [4, 6, 6, 4, 4, 4], fingers: "1 3 4 1 1 1", baseFret: 4 },
  Abm: { frets: [4, 6, 6, 4, 4, 4], fingers: "1 3 4 1 1 1", baseFret: 4 },
  A: { frets: ["x", 0, 2, 2, 2, 0], fingers: "x 0 1 2 3 0" },
  Am: { frets: ["x", 0, 2, 2, 1, 0], fingers: "x 0 2 3 1 0" },
  "A#": { frets: ["x", 1, 3, 3, 3, 1], fingers: "x 1 3 3 3 1", baseFret: 1 },
  Bb: { frets: ["x", 1, 3, 3, 3, 1], fingers: "x 1 3 3 3 1", baseFret: 1 },
  "A#m": { frets: ["x", 1, 3, 3, 2, 1], fingers: "x 1 3 4 2 1", baseFret: 1 },
  Bbm: { frets: ["x", 1, 3, 3, 2, 1], fingers: "x 1 3 4 2 1", baseFret: 1 },
  B: { frets: ["x", 2, 4, 4, 4, 2], fingers: "x 1 3 3 3 1", baseFret: 2 },
  Bm: { frets: ["x", 2, 4, 4, 3, 2], fingers: "x 1 3 4 2 1", baseFret: 2 },
};

function GuitarChordDiagram({ chordName }: { chordName: string }) {
  const cleanName = chordName.replace(/7|maj|sus|add|dim|aug/gi, "");
  const shape = GUITAR_CHORD_SHAPES[cleanName] || GUITAR_CHORD_SHAPES[chordName];
  const baseFret = shape?.baseFret || 1;

  return (
    <div className="flex flex-col items-center bg-white border border-slate-200 rounded-lg p-2.5 shadow-sm min-w-[90px]">
      <span className="text-sm font-extrabold text-indigo-700 mb-1">{chordName}</span>
      {shape ? (
        <svg width="76" height="84" viewBox="0 0 76 84" className="overflow-visible">
          {baseFret === 1 ? (
            <line x1="14" y1="14" x2="64" y2="14" stroke="#1e293b" strokeWidth="3" />
          ) : (
            <text x="2" y="25" fontSize="9" fontWeight="bold" fill="#475569">
              {baseFret}fr
            </text>
          )}
          {[0, 1, 2, 3, 4].map((row) => (
            <line
              key={row}
              x1="14"
              y1={14 + row * 14}
              x2="64"
              y2={14 + row * 14}
              stroke="#94a3b8"
              strokeWidth="1"
            />
          ))}
          {[0, 1, 2, 3, 4, 5].map((col) => (
            <line
              key={col}
              x1={14 + col * 10}
              y1="14"
              x2={14 + col * 10}
              y2="70"
              stroke="#64748b"
              strokeWidth={col === 0 ? "1.6" : "1"}
            />
          ))}
          {shape.frets.map((fret, idx) => {
            const x = 14 + idx * 10;
            if (fret === "x") {
              return (
                <text key={idx} x={x - 3} y="10" fontSize="9" fontWeight="bold" fill="#ef4444">
                  ×
                </text>
              );
            }
            if (fret === 0) {
              return (
                <circle
                  key={idx}
                  cx={x}
                  cy="7"
                  r="3"
                  fill="none"
                  stroke="#10b981"
                  strokeWidth="1.4"
                />
              );
            }
            const relFret = fret - baseFret + 1;
            if (relFret >= 1 && relFret <= 4) {
              const cy = 14 + (relFret - 0.5) * 14;
              return <circle key={idx} cx={x} cy={cy} r="4" fill="#4f46e5" />;
            }
            return null;
          })}
        </svg>
      ) : (
        <div className="h-[84px] flex items-center justify-center text-[11px] text-slate-400 text-center">
          운지표
          <br />
          준비중
        </div>
      )}
    </div>
  );
}

interface TimelineStep {
  timeSec: number;
  notes: { pitchStr: string; durationSec: number }[];
  moveCursor: boolean;
  visualStepIndex: number;
  measureIdx: number;
  localBeat: number;
}

export default function MusicStudio() {
  const containerRef = useRef<HTMLDivElement>(null);
  const osmdRef = useRef<OpenSheetMusicDisplay | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const samplerRef = useRef<Tone.Sampler | null>(null);

  const scheduledIdsRef = useRef<number[]>([]);
  const pausedOffsetSecRef = useRef<number>(0);
  const lastScrollTimeRef = useRef<number>(0);
  const touchStartYRef = useRef<number | null>(null);

  const timelineRef = useRef<TimelineStep[]>([]);
  const stepIndexRef = useRef<number>(0);

  const [rawXml, setRawXml] = useState<string>("");
  const [renderedXml, setRenderedXml] = useState<string>("");
  const [audioXml, setAudioXml] = useState<string>("");
  const [detectedKey, setDetectedKey] = useState<string>("C major");
  const [measureChords, setMeasureChords] = useState<string[]>([]);
  const [initialKey, setInitialKey] = useState<string>("C major");
  const [initialChords, setInitialChords] = useState<string[]>([]);
  const [editingChordIdx, setEditingChordIdx] = useState<number | null>(null);
  const [editingChordVal, setEditingChordVal] = useState<string>("");
  const [inlineChordPopup, setInlineChordPopup] = useState<{
    idx: number;
    x: number;
    y: number;
    val: string;
  } | null>(null);

  const [semitones, setSemitones] = useState<number>(0);
  const [solfegeMode, setSolfegeMode] = useState<SolfegeMode>("none");
  const [isSatb, setIsSatb] = useState<boolean>(false);
  const [sopOctaveUp, setSopOctaveUp] = useState<boolean>(true);
  const [activeParts, setActiveParts] = useState<string[]>([...ALL_PARTS]);
  const [showChords, setShowChords] = useState<boolean>(false);

  const [accompanimentStyle, setAccompanimentStyle] = useState<AccompanimentStyle>("none");
  const [showAccompaniment, setShowAccompaniment] = useState<boolean>(true);

  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isPaused, setIsPaused] = useState<boolean>(false);
  const [playProgress, setPlayProgress] = useState<{ current: number; total: number }>({
    current: 0,
    total: 0,
  });

  const [tempo, setTempo] = useState<number>(100);
  const [loading, setLoading] = useState<boolean>(false);
  const [uploading, setUploading] = useState<boolean>(false);
  const [uploadElapsed, setUploadElapsed] = useState<number>(0);

  useEffect(() => {
    if (!uploading) {
      setUploadElapsed(0);
      return;
    }
    const timer = setInterval(() => {
      setUploadElapsed((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [uploading]);
  const [pianoLoaded, setPianoLoaded] = useState<boolean>(false);
  const [uploadStatus, setUploadStatus] = useState<string>("");
  const [mobileSheetOpen, setMobileSheetOpen] = useState<boolean>(false);

  useEffect(() => {
    const sampler = new Tone.Sampler({
      urls: {
        A0: "A0.mp3",
        C1: "C1.mp3",
        "D#1": "Ds1.mp3",
        "F#1": "Fs1.mp3",
        A1: "A1.mp3",
        C2: "C2.mp3",
        "D#2": "Ds2.mp3",
        "F#2": "Fs2.mp3",
        A2: "A2.mp3",
        C3: "C3.mp3",
        "D#3": "Ds3.mp3",
        "F#3": "Fs3.mp3",
        A3: "A3.mp3",
        C4: "C4.mp3",
        "D#4": "Ds4.mp3",
        "F#4": "Fs4.mp3",
        A4: "A4.mp3",
        C5: "C5.mp3",
        "D#5": "Ds5.mp3",
        "F#5": "Fs5.mp3",
        A5: "A5.mp3",
        C6: "C6.mp3",
        "D#6": "Ds6.mp3",
        "F#6": "Fs6.mp3",
        A6: "A6.mp3",
        C7: "C7.mp3",
        "D#7": "Ds7.mp3",
        "F#7": "Fs7.mp3",
        A7: "A7.mp3",
        C8: "C8.mp3",
      },
      release: 1.2,
      baseUrl: "https://tonejs.github.io/audio/salamander/",
      onload: () => {
        setPianoLoaded(true);
      },
    }).toDestination();

    sampler.volume.value = -3;
    samplerRef.current = sampler;

    return () => {
      sampler.dispose();
    };
  }, []);

  useEffect(() => {
    fetch(`${API_BASE}/api/sample`)
      .then((res) => res.json())
      .then((data) => {
        setRawXml(data.xml);
        setRenderedXml(data.xml);
        setAudioXml(data.xml);
        setDetectedKey(data.key);
        setInitialKey(data.key);
        if (data.chords) {
          setMeasureChords(data.chords);
          setInitialChords(data.chords);
        }
      })
      .catch((err) => console.error("백엔드 연결 오류:", err));
  }, []);

  const getUnrolledMeasureOrder = (measures: Element[]): number[] => {
    const order: number[] = [];
    let i = 0;
    let repeatStartIdx = 0;
    let pass = 1;
    const visitedBackwards = new Set<string>();

    while (i < measures.length) {
      const m = measures[i];

      const forwardRepeat = m.querySelector('barline repeat[direction="forward"]');
      if (forwardRepeat) {
        repeatStartIdx = i;
      }

      const endingStart = m.querySelector('barline ending[type="start"]');
      if (endingStart) {
        const endingNums = (endingStart.getAttribute("number") || "1")
          .split(",")
          .map((n) => Number(n.trim()));
        if (!endingNums.includes(pass)) {
          // 현재 pass(예: 2번 볼타)에 해당하는 다음 ending[type="start"] 마디가 있으면 그 위치로 즉시 점프
          let nextPassIdx = -1;
          for (let j = i + 1; j < measures.length; j++) {
            const nextStart = measures[j].querySelector('barline ending[type="start"]');
            if (nextStart) {
              const nextNums = (nextStart.getAttribute("number") || "1")
                .split(",")
                .map((n) => Number(n.trim()));
              if (nextNums.includes(pass)) {
                nextPassIdx = j;
                break;
              }
            }
          }
          if (nextPassIdx !== -1) {
            i = nextPassIdx;
            continue;
          }
          while (i < measures.length) {
            const endStop = measures[i].querySelector(
              'barline ending[type="stop"], barline ending[type="discontinue"]'
            );
            i++;
            if (endStop) break;
          }
          continue;
        }
      }

      order.push(i);

      const backwardRepeat = m.querySelector('barline repeat[direction="backward"]');
      if (backwardRepeat) {
        const times = Number(backwardRepeat.getAttribute("times") || "2");
        const key = `${i}_${pass}`;
        if (pass < times && !visitedBackwards.has(key)) {
          visitedBackwards.add(key);
          pass += 1;
          i = repeatStartIdx;
          continue;
        } else {
          pass = 1;
        }
      }

      i++;
    }

    return order;
  };

  const buildTimelineFromAudioXml = (
    xmlStr: string,
    displayXmlStr: string,
    bpm: number
  ): TimelineStep[] => {
    const parser = new DOMParser();
    const doc = parser.parseFromString(xmlStr, "application/xml");
    const secondsPerBeat = 60 / bpm;

    interface AudioNoteEvent {
      startBeat: number;
      endBeat: number;
      pitchStr: string;
      isTieCont: boolean;
    }

    const allEvents: AudioNoteEvent[] = [];
    const parts = Array.from(doc.getElementsByTagName("part"));

    parts.forEach((partEl) => {
      let divisions = 1;
      let cursorBeat = 0;

      const measures = Array.from(partEl.getElementsByTagName("measure"));
      const firstDivEl = partEl.getElementsByTagName("divisions")[0];
      if (firstDivEl && firstDivEl.textContent) {
        divisions = Math.max(1, parseInt(firstDivEl.textContent, 10));
      }

      const masterPartMeasures = parts[0] ? Array.from(parts[0].getElementsByTagName("measure")) : [];
        const masterMeasureOrder = getUnrolledMeasureOrder(masterPartMeasures);
        const measureOrder = masterMeasureOrder.length > 0 ? masterMeasureOrder.filter((idx) => idx < measures.length) : getUnrolledMeasureOrder(measures);

      measureOrder.forEach((mIdx) => {
        const mEl = measures[mIdx];
        const divEl = mEl.getElementsByTagName("divisions")[0];
        if (divEl && divEl.textContent) {
          divisions = Math.max(1, parseInt(divEl.textContent, 10));
        }

        let lastChordStartBeat = cursorBeat;
        const children = Array.from(mEl.children);

        children.forEach((child) => {
          if (child.tagName === "backup") {
            const dur = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
            cursorBeat = Math.max(0, cursorBeat - dur / divisions);
          } else if (child.tagName === "forward") {
            const dur = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
            cursorBeat += dur / divisions;
          } else if (child.tagName === "note") {
            const isChord = child.getElementsByTagName("chord").length > 0;
            const isRest = child.getElementsByTagName("rest").length > 0;
            const durVal = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
            const durBeats = durVal / divisions;

            const startB = isChord ? lastChordStartBeat : cursorBeat;
            if (!isChord) {
              lastChordStartBeat = cursorBeat;
              cursorBeat += durBeats;
            }

            if (!isRest && durBeats > 0) {
              const pitchEl = child.getElementsByTagName("pitch")[0];
              if (pitchEl) {
                const step = pitchEl.getElementsByTagName("step")[0]?.textContent || "C";
                const alter = parseInt(pitchEl.getElementsByTagName("alter")[0]?.textContent || "0", 10);
                const octave = pitchEl.getElementsByTagName("octave")[0]?.textContent || "4";

                const acc = alter === 1 ? "#" : alter === -1 ? "b" : "";
                const pitchStr = `${step}${acc}${octave}`;

                const tieEls = Array.from(child.getElementsByTagName("tie"));
                const hasStop = tieEls.some((t) => t.getAttribute("type") === "stop");

                allEvents.push({
                  startBeat: Math.round(startB * 1000) / 1000,
                  endBeat: Math.round((startB + durBeats) * 1000) / 1000,
                  pitchStr,
                  isTieCont: hasStop,
                });
              }
            }
          }
        });
      });
    });

    const renderedDoc = parser.parseFromString(displayXmlStr || xmlStr, "application/xml");
    const renderedParts = Array.from(renderedDoc.getElementsByTagName("part"));
    const renderedMeasures = renderedParts[0]
      ? Array.from(renderedParts[0].getElementsByTagName("measure"))
      : [];

    const measureStartCursorIdx: number[] = [];
    const measureLocalBeatOffsets: number[][] = [];
    let rawCursorCount = 0;

    const unionLocalBeatsPerMeasure: Set<number>[] = renderedMeasures.map(() => new Set<number>());

      renderedParts.forEach((pEl) => {
        let divisions = 1;
        const firstDivEl = pEl.getElementsByTagName("divisions")[0];
        if (firstDivEl && firstDivEl.textContent) {
          divisions = Math.max(1, parseInt(firstDivEl.textContent, 10));
        }

        Array.from(pEl.getElementsByTagName("measure")).forEach((mEl, mIdx) => {
          if (mIdx >= unionLocalBeatsPerMeasure.length) return;
          const localBeats = unionLocalBeatsPerMeasure[mIdx];
          let mBeat = 0;

          const divEl = mEl.getElementsByTagName("divisions")[0];
          if (divEl && divEl.textContent) {
            divisions = Math.max(1, parseInt(divEl.textContent, 10));
          }

          Array.from(mEl.children).forEach((child) => {
            if (child.tagName === "backup") {
              const dur = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
              mBeat = Math.max(0, mBeat - dur / divisions);
            } else if (child.tagName === "forward") {
              const dur = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
              mBeat += dur / divisions;
            } else if (child.tagName === "note") {
              const isChord = child.getElementsByTagName("chord").length > 0;
              const durVal = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
              const durBeats = durVal / divisions;
              if (!isChord && durBeats > 0) {
                localBeats.add(Math.round(mBeat * 1000) / 1000);
                mBeat += durBeats;
              }
            }
          });
        });
      });

      unionLocalBeatsPerMeasure.forEach((localSet, mIdx) => {
        measureStartCursorIdx[mIdx] = rawCursorCount;
        const sortedLocal = Array.from(localSet).sort((a, b) => a - b);
        measureLocalBeatOffsets[mIdx] = sortedLocal;
        rawCursorCount += sortedLocal.length;
      });

      const visualBeatToCursorIdx = new Map<number, { cursorIdx: number; measureIdx: number; localBeat: number }>();
    const visualOrder = getUnrolledMeasureOrder(renderedMeasures);
    let accumulatedVisualBeat = 0;

    let visDivisions = 1;
    const firstVisDiv = renderedParts[0]?.getElementsByTagName("divisions")[0];
    if (firstVisDiv && firstVisDiv.textContent) {
      visDivisions = Math.max(1, parseInt(firstVisDiv.textContent, 10));
    }

    visualOrder.forEach((mIdx) => {
      const mEl = renderedMeasures[mIdx];
      if (!mEl) return;

      const divEl = mEl.getElementsByTagName("divisions")[0];
      if (divEl && divEl.textContent) {
        visDivisions = Math.max(1, parseInt(divEl.textContent, 10));
      }

      const baseCursor = measureStartCursorIdx[mIdx] ?? 0;
      const offsets = measureLocalBeatOffsets[mIdx] ?? [];
      offsets.forEach((off, localIdx) => {
        const globalBeat = Math.round((accumulatedVisualBeat + off) * 1000) / 1000;
        visualBeatToCursorIdx.set(globalBeat, { cursorIdx: baseCursor + localIdx, measureIdx: mIdx, localBeat: off });
      });

      let mTotalBeat = 0;
      Array.from(mEl.children).forEach((child) => {
        if (child.tagName === "backup") {
          const dur = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
          mTotalBeat = Math.max(0, mTotalBeat - dur / visDivisions);
        } else if (child.tagName === "forward") {
          const dur = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
          mTotalBeat += dur / visDivisions;
        } else if (child.tagName === "note") {
          const isChord = child.getElementsByTagName("chord").length > 0;
          const durVal = parseInt(child.getElementsByTagName("duration")[0]?.textContent || "0", 10);
          if (!isChord && durVal > 0) {
            mTotalBeat += durVal / visDivisions;
          }
        }
      });
      accumulatedVisualBeat += mTotalBeat;
    });

    const combinedBeats = new Set<number>([
      ...allEvents.map((e) => e.startBeat),
      ...Array.from(visualBeatToCursorIdx.keys()),
    ]);
    const beatPoints = Array.from(combinedBeats).sort((a, b) => a - b);

    const steps: TimelineStep[] = [];

    beatPoints.forEach((bStart) => {
      const startingNotes = allEvents
        .filter((ev) => Math.abs(ev.startBeat - bStart) < 0.005 && !ev.isTieCont)
        .map((ev) => ({
          pitchStr: ev.pitchStr,
          durationSec: Math.max(0.08, (ev.endBeat - ev.startBeat) * secondsPerBeat),
        }));

      let matchedCursorIdx: { cursorIdx: number; measureIdx: number; localBeat: number } | undefined = undefined;
      for (const [vBeat, cIdx] of visualBeatToCursorIdx.entries()) {
        if (Math.abs(vBeat - bStart) < 0.005) {
          matchedCursorIdx = cIdx;
          break;
        }
      }

      if (startingNotes.length > 0 || matchedCursorIdx !== undefined) {
        steps.push({
          timeSec: bStart * secondsPerBeat,
          notes: startingNotes,
          moveCursor: matchedCursorIdx !== undefined,
          visualStepIndex: matchedCursorIdx?.cursorIdx ?? 0,
          measureIdx: matchedCursorIdx?.measureIdx ?? -1,
          localBeat: matchedCursorIdx?.localBeat ?? 0,
        });
      }
    });

    return steps;
  };

  const renderOsmdWithResponsiveScale = () => {
    const osmd = osmdRef.current;
    const container = containerRef.current;
    if (!osmd || !container) return;

    const rules = osmd.EngravingRules;
    const hasAcc = accompanimentStyle !== "none" && showAccompaniment;
    const isDense = hasAcc || isSatb;
    const isMobile = window.innerWidth < 768;
    const boxWidth = container.getBoundingClientRect().width || window.innerWidth - 32;

    const desktopZoom = hasAcc && isSatb ? 0.76 : isDense ? 0.85 : 1.0;
    osmd.zoom = isMobile ? Math.max(0.34, (boxWidth / 880) * (isDense ? 0.86 : 0.96)) : desktopZoom;

    rules.SoftmaxFactorVexFlow = isMobile ? 6 : 15;
    const hasFiveMeasureSystem = (renderedXml || "").includes('<print new-system="yes"/>') && (renderedXml || "").split('<print new-system="yes"/>')[0].split("<measure").length - 1 >= 5;
    const effectiveDense = isDense || hasFiveMeasureSystem;
    rules.VoiceSpacingMultiplierVexflow = isMobile ? 0.46 : effectiveDense ? 0.58 : 0.78;
    rules.VoiceSpacingAddendVexflow = isMobile ? 0.6 : effectiveDense ? 1.1 : 2.2;
    // 페이지 좌우 여백 축소 및 음표/악보 크기 약 12% 축소(0.88배)로 5마디 행을 한 줄에 강제 고정
    const rAny = rules as any;
    rAny.PageLeftMargin = isMobile ? 1.5 : 2.2;
    rAny.PageRightMargin = isMobile ? 1.5 : 2.2;
    rAny.SystemLeftMargin = 0.0;
    rAny.SystemRightMargin = 0.0;
    rAny.MinNoteDistance = isMobile ? 1.6 : 2.0;
    osmd.Zoom = isMobile ? 0.82 : 0.88;
    rules.NewSystemAtXMLNewSystemAttribute = true;
    rules.NewPageAtXMLNewPageAttribute = false;

    container.style.width = "100%";
    container.style.overflowX = "hidden";
    osmd.render();

    const innerDiv = container.querySelector("div");
    if (innerDiv) {
      innerDiv.style.width = "100%";
      innerDiv.style.maxWidth = "100%";
      innerDiv.style.overflowX = "hidden";
    }

    const svgEl = container.querySelector("svg");
    if (svgEl) {
      const w = parseFloat(svgEl.getAttribute("width") || "0");
      const h = parseFloat(svgEl.getAttribute("height") || "0");
      if (w > 0 && h > 0 && !svgEl.getAttribute("viewBox")) {
        svgEl.setAttribute("viewBox", `0 0 ${w} ${h}`);
      }
      svgEl.removeAttribute("width");
      svgEl.removeAttribute("height");
      svgEl.style.width = "100%";
      svgEl.style.maxWidth = "100%";
      svgEl.style.height = "auto";
      svgEl.style.display = "block";
    }

    attachNoteClickHandlers();
  };

  useEffect(() => {
    if (!renderedXml || !containerRef.current) return;

    if (!osmdRef.current) {
      osmdRef.current = new OpenSheetMusicDisplay(containerRef.current, {
        autoResize: false,
        backend: "svg",
        drawTitle: true,
        drawPartNames: true,
        followCursor: true,
        coloringMode: 0,
        newSystemFromXML: true,
      });
    }

    osmdRef.current
      .load(renderedXml)
      .then(() => {
        renderOsmdWithResponsiveScale();

        const built = buildTimelineFromAudioXml(audioXml || renderedXml, renderedXml, tempo);
        timelineRef.current = built;
        setPlayProgress({ current: 0, total: built.length });
      })
      .catch((err) => console.error("OSMD 렌더링 오류:", err));
  }, [renderedXml, audioXml]);

  useEffect(() => {
    if (!renderedXml) return;
    const built = buildTimelineFromAudioXml(audioXml || renderedXml, renderedXml, tempo);
    timelineRef.current = built;
    if (!isPlaying && !isPaused) {
      setPlayProgress({ current: 0, total: built.length });
    }
  }, [tempo]);

  const attachNoteClickHandlers = () => {
    const container = containerRef.current;
    const osmd = osmdRef.current;
    if (!container || !osmd) return;

    const noteHeads = container.querySelectorAll(".vf-notehead, .vf-stavenote");
    noteHeads.forEach((el) => {
      const svgEl = el as HTMLElement;
      svgEl.style.cursor = "pointer";
      svgEl.onclick = (ev: MouseEvent) => {
        ev.stopPropagation();
        const rect = svgEl.getBoundingClientRect();
        const clickX = rect.left + rect.width / 2;
        const clickY = rect.top + rect.height / 2;
        jumpAndPlayFromScreenPoint(clickX, clickY);
      };
    });

    if (showChords && measureChords.length > 0) {
      const textEls = Array.from(container.querySelectorAll("svg text"));
      const chordRegex = /^[A-G](#|b)?(m|maj|min|dim|aug|sus|add|7|9|11|13|6|5|\/[A-G](#|b)?)*$/;
      const chordTextNodes = textEls.filter((el) => {
        const txt = (el.textContent || "").trim();
        return txt.length > 0 && chordRegex.test(txt);
      });

      chordTextNodes.sort((a, b) => {
        const ra = a.getBoundingClientRect();
        const rb = b.getBoundingClientRect();
        if (Math.abs(ra.top - rb.top) > 35) return ra.top - rb.top;
        return ra.left - rb.left;
      });

      chordTextNodes.forEach((el, seqIdx) => {
        const svgText = el as SVGTextElement;
        svgText.style.cursor = "pointer";
        svgText.style.fill = "#0f766e";
        svgText.style.fontWeight = "700";

        svgText.onmouseenter = () => {
          svgText.style.fill = "#4f46e5";
          svgText.style.textDecoration = "underline";
        };
        svgText.onmouseleave = () => {
          svgText.style.fill = "#0f766e";
          svgText.style.textDecoration = "none";
        };

        svgText.onclick = (ev: MouseEvent) => {
          ev.stopPropagation();
          const rect = svgText.getBoundingClientRect();
          const targetMeasureIdx = Math.min(measureChords.length - 1, seqIdx);
          setInlineChordPopup({
            idx: targetMeasureIdx,
            x: rect.left + window.scrollX,
            y: rect.top + window.scrollY - 44,
            val: measureChords[targetMeasureIdx] || (svgText.textContent || "").trim(),
          });
        };
      });
    }
  };

  const jumpAndPlayFromScreenPoint = async (clientX: number, clientY: number) => {
    const osmd = osmdRef.current;
    const cursor = osmd?.cursor;
    const targetXml = audioXml || renderedXml;
    if (!osmd || !cursor || !targetXml) return;

    const steps = buildTimelineFromAudioXml(targetXml, renderedXml, tempo);
    if (steps.length === 0) return;

    clearScheduledEvents();
    if (samplerRef.current) {
      samplerRef.current.releaseAll();
    }

    const prevFollow = osmd.FollowCursor;
    osmd.FollowCursor = false;
    cursor.reset();
    cursor.show();

    let bestVisualIdx = 0;
    let bestDist = Infinity;
    let vIdx = 0;

    while (!cursor.Iterator.EndReached) {
      const cursorEl = (cursor as unknown as { cursorElement?: HTMLElement }).cursorElement;
      if (cursorEl) {
        const cRect = cursorEl.getBoundingClientRect();
        const cx = cRect.left + cRect.width / 2;
        const dy = clientY >= cRect.top - 12 && clientY <= cRect.bottom + 12 ? 0 : Math.min(Math.abs(clientY - cRect.top), Math.abs(clientY - cRect.bottom));
        const dx = Math.abs(cx - clientX);
        const dist = dy * 50.0 + dx;
        if (dist < bestDist) {
          bestDist = dist;
          bestVisualIdx = vIdx;
        }
      }
      cursor.next();
      vIdx++;
    }

    cursor.reset();
    cursor.show();
    for (let i = 0; i < bestVisualIdx; i++) {
      if (!cursor.Iterator.EndReached) {
        cursor.next();
      }
    }
    osmd.FollowCursor = prevFollow;

    const iterAny = cursor.Iterator as unknown as { CurrentMeasureIndex?: number; CurrentVoiceEntries?: { Timestamp?: { RealValue?: number } }[] }; const clickedMeasureIdx = typeof iterAny.CurrentMeasureIndex === "number" ? iterAny.CurrentMeasureIndex : -1; const rawRel = iterAny.CurrentVoiceEntries?.[0]?.Timestamp?.RealValue; const clickedLocalBeat = typeof rawRel === "number" ? Math.round(rawRel * 4 * 1000) / 1000 : -1; let targetStepIdx = -1; if (clickedMeasureIdx >= 0 && clickedLocalBeat >= 0) { let bestDiff = Infinity; steps.forEach((st, idx) => { if (st.moveCursor && st.measureIdx === clickedMeasureIdx) { const d = Math.abs(st.localBeat - clickedLocalBeat); if (d < bestDiff) { bestDiff = d; targetStepIdx = idx; } } }); } if (targetStepIdx < 0) targetStepIdx = steps.findIndex((st) => st.moveCursor && st.visualStepIndex === bestVisualIdx);
    if (targetStepIdx < 0) targetStepIdx = 0;

    timelineRef.current = steps;
    stepIndexRef.current = targetStepIdx;
    pausedOffsetSecRef.current = steps[targetStepIdx].timeSec;
    setPlayProgress({ current: targetStepIdx, total: steps.length });

    await startPlaybackFromStep(targetStepIdx, steps);
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.code === "Space") {
        e.preventDefault();
        if (isPlaying) {
          pausePlayback();
        } else {
          startOrResumePlayback();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  });

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    stopPlayback();
    setUploading(true);
    setUploadStatus(`'${file.name}' 분석 및 악보 변환 중...`);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const startRes = await fetch(`${API_BASE}/api/upload/async`, {
        method: "POST",
        body: formData,
      });
      const startData = await startRes.json();
      if (!startRes.ok || !startData.job_id) {
        alert(startData.detail || "파일 업로드에 실패했습니다.");
        setUploadStatus("");
        return;
      }

      let data: any = null;
      while (true) {
        await new Promise((r) => setTimeout(r, 3000));
        const pollRes = await fetch(`${API_BASE}/api/jobs/${startData.job_id}`);
        const pollData = await pollRes.json();
        if (!pollRes.ok) {
          alert(pollData.detail || "작업 상태 확인에 실패했습니다.");
          setUploadStatus("");
          return;
        }
        if (pollData.status === "done") {
          data = pollData;
          break;
        }
        if (pollData.status === "error") {
          alert(pollData.detail || "파일 변환에 실패했습니다.");
          setUploadStatus("");
          return;
        }
      }

      setSemitones(0);
      setSolfegeMode("none");
      setIsSatb(false);
      setAccompanimentStyle("none");
      setActiveParts([...ALL_PARTS]);
      setRawXml(data.xml);
      setRenderedXml(data.xml);
      setAudioXml(data.xml);
      setDetectedKey(data.key);
      setInitialKey(data.key);
      setMeasureChords(data.chords || []);
      setInitialChords(data.chords || []);
      setUploadStatus(`완료: ${file.name}`);
      setMobileSheetOpen(false);
    } catch (err) {
      console.error(err);
      alert("서버와 통신 중 오류가 발생했습니다.");
      setUploadStatus("");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const applyScoreChanges = async (
    nextSemitones: number,
    nextSolfege: SolfegeMode,
    nextSatb: boolean,
    nextSopOctaveUp: boolean,
    nextActiveParts: string[],
    nextShowChords: boolean,
    nextChords: string[],
    nextAccStyle: AccompanimentStyle,
    nextShowAcc: boolean
  ) => {
    if (!rawXml) return;
    stopPlayback();
    setLoading(true);
    try {
      const formData = new FormData();
      formData.append("xml_data", rawXml);
      formData.append("semitones", String(nextSemitones));
      formData.append("solfege_mode", nextSolfege);
      formData.append("make_satb", String(nextSatb));
      formData.append("sop_octave_up", String(nextSopOctaveUp));
      formData.append("active_parts", nextActiveParts.join(","));
      formData.append("show_chords", String(nextShowChords));
      formData.append("chords_json", JSON.stringify(nextChords));
      formData.append("accompaniment_style", nextAccStyle);
      formData.append("show_accompaniment", String(nextShowAcc));

      const res = await fetch(`${API_BASE}/api/process`, {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      setRenderedXml(data.xml);
      setAudioXml(data.audio_xml || data.xml);
      setDetectedKey(data.key);
    } catch (err) {
      console.error("악보 변환 오류:", err);
    } finally {
      setLoading(false);
    }
  };

  const handleTranspose = (delta: number) => {
    const next = semitones + delta;
    setSemitones(next);
    applyScoreChanges(
      next,
      solfegeMode,
      isSatb,
      sopOctaveUp,
      activeParts,
      showChords,
      measureChords,
      accompanimentStyle,
      showAccompaniment
    );
  };

  const handleAltoSaxTranspose = () => {
    const next = semitones === -3 ? 0 : -3;
    setSemitones(next);
    applyScoreChanges(
      next,
      solfegeMode,
      isSatb,
      sopOctaveUp,
      activeParts,
      showChords,
      measureChords,
      accompanimentStyle,
      showAccompaniment
    );
  };

  const handleSolfegeChange = (mode: SolfegeMode) => {
    setSolfegeMode(mode);
    applyScoreChanges(
      semitones,
      mode,
      isSatb,
      sopOctaveUp,
      activeParts,
      showChords,
      measureChords,
      accompanimentStyle,
      showAccompaniment
    );
  };

  const handleSatbToggle = () => {
    const next = !isSatb;
    setIsSatb(next);
    applyScoreChanges(
      semitones,
      solfegeMode,
      next,
      sopOctaveUp,
      activeParts,
      showChords,
      measureChords,
      accompanimentStyle,
      showAccompaniment
    );
  };

  const handleSopOctaveToggle = () => {
    const next = !sopOctaveUp;
    setSopOctaveUp(next);
    if (isSatb) {
      applyScoreChanges(
        semitones,
        solfegeMode,
        isSatb,
        next,
        activeParts,
        showChords,
        measureChords,
        accompanimentStyle,
        showAccompaniment
      );
    }
  };

  const handleTogglePart = (partName: string) => {
    let next: string[];
    if (activeParts.includes(partName)) {
      if (activeParts.length === 1) return;
      next = activeParts.filter((p) => p !== partName);
    } else {
      next = ALL_PARTS.filter((p) => activeParts.includes(p) || p === partName);
    }
    setActiveParts(next);
    if (isSatb) {
      applyScoreChanges(
        semitones,
        solfegeMode,
        isSatb,
        sopOctaveUp,
        next,
        showChords,
        measureChords,
        accompanimentStyle,
        showAccompaniment
      );
    }
  };

  const handleToggleChords = () => {
    const next = !showChords;
    setShowChords(next);
    applyScoreChanges(
      semitones,
      solfegeMode,
      isSatb,
      sopOctaveUp,
      activeParts,
      next,
      measureChords,
      accompanimentStyle,
      showAccompaniment
    );
  };

  const handleResetToOriginal = () => {
    if (!rawXml) return;
    stopPlayback();
    setSemitones(0);
    setSolfegeMode("none");
    setIsSatb(false);
    setSopOctaveUp(true);
    setActiveParts([...ALL_PARTS]);
    setShowChords(false);
    setAccompanimentStyle("none");
    setShowAccompaniment(true);
    setTempo(100);
    setEditingChordIdx(null);
    setInlineChordPopup(null);
    setDetectedKey(initialKey);
    setMeasureChords([...initialChords]);
    setRenderedXml(rawXml);
    setAudioXml(rawXml);
  };

  const handleAccompanimentStyleChange = (nextStyle: AccompanimentStyle) => {
    setAccompanimentStyle(nextStyle);
    applyScoreChanges(
      semitones,
      solfegeMode,
      isSatb,
      sopOctaveUp,
      activeParts,
      showChords,
      measureChords,
      nextStyle,
      showAccompaniment
    );
  };

  const handleToggleShowAccompaniment = () => {
    const nextShow = !showAccompaniment;
    setShowAccompaniment(nextShow);
    if (accompanimentStyle !== "none") {
      applyScoreChanges(
        semitones,
        solfegeMode,
        isSatb,
        sopOctaveUp,
        activeParts,
        showChords,
        measureChords,
        accompanimentStyle,
        nextShow
      );
    }
  };

  const handleSaveEditedChord = (idx: number) => {
    const updated = [...measureChords];
    updated[idx] = editingChordVal.trim() || updated[idx];
    setMeasureChords(updated);
    setEditingChordIdx(null);
    applyScoreChanges(
      semitones,
      solfegeMode,
      isSatb,
      sopOctaveUp,
      activeParts,
      true,
      updated,
      accompanimentStyle,
      showAccompaniment
    );
    if (!showChords) setShowChords(true);
  };

  const clearScheduledEvents = () => {
    const transport = Tone.getTransport();
    transport.stop();
    transport.cancel(0);
    scheduledIdsRef.current = [];
  };

  const startPlaybackFromStep = async (startStepIdx: number, steps: TimelineStep[]) => {
    if (!samplerRef.current || steps.length === 0) return;

    await Tone.start();
    if (!pianoLoaded) {
      await Tone.loaded();
    }

    const transport = Tone.getTransport();
    transport.stop();
    transport.cancel(0);

    const safeStartIdx = Math.max(0, Math.min(steps.length - 1, startStepIdx));
    const startOffset = steps[safeStartIdx].timeSec;

    setIsPlaying(true);
    setIsPaused(false);
    setMobileSheetOpen(false);

    steps.forEach((step, idx) => {
      if (idx < safeStartIdx) return;
      const scheduleTime = Math.max(0, step.timeSec - startOffset);

      if (step.notes.length > 0) {
        const audioId = transport.schedule((time) => {
          step.notes.forEach((n) => {
            try {
              samplerRef.current?.triggerAttackRelease(n.pitchStr, n.durationSec, time);
            } catch (e) {
              console.warn("음표 재생 스킵:", n.pitchStr, e);
            }
          });
        }, scheduleTime);
        scheduledIdsRef.current.push(audioId);
      }

      const drawId = transport.schedule((time) => {
        Tone.Draw.schedule(() => {
          stepIndexRef.current = idx + 1;
          setPlayProgress({ current: idx + 1, total: steps.length });

          const cursor = osmdRef.current?.cursor;
          if (cursor && step.moveCursor) {
            if (idx > safeStartIdx && !cursor.Iterator.EndReached) {
              cursor.next();
            }
            const nowMs = performance.now();
            if (nowMs - lastScrollTimeRef.current > 700) {
              lastScrollTimeRef.current = nowMs;
              const cursorImg = (cursor as unknown as { cursorElement?: HTMLElement }).cursorElement;
              if (cursorImg) {
                cursorImg.scrollIntoView({ behavior: "auto", block: "nearest", inline: "nearest" });
              }
            }
          }
        }, time);
      }, scheduleTime);
      scheduledIdsRef.current.push(drawId);
    });

    const lastStep = steps[steps.length - 1];
    const endSec = Math.max(0.5, lastStep.timeSec - startOffset + 1.2);
    const endId = transport.schedule(() => {
      Tone.Draw.schedule(() => {
        stopPlayback();
      }, Tone.now());
    }, endSec);
    scheduledIdsRef.current.push(endId);

    transport.start("+0.03");
  };

  const startOrResumePlayback = async () => {
    const targetXml = audioXml || renderedXml;
    if (!targetXml || !samplerRef.current) return;

    let steps = timelineRef.current;
    if (steps.length === 0) {
      steps = buildTimelineFromAudioXml(targetXml, renderedXml, tempo);
      timelineRef.current = steps;
    }
    if (steps.length === 0) return;

    if (!isPaused) {
      stepIndexRef.current = 0;
      pausedOffsetSecRef.current = 0;
      setPlayProgress({ current: 0, total: steps.length });

      const cursor = osmdRef.current?.cursor;
      if (cursor) {
        cursor.reset();
        cursor.show();
      }
      await startPlaybackFromStep(0, steps);
    } else {
      const cursor = osmdRef.current?.cursor;
      if (cursor) cursor.show();
      await startPlaybackFromStep(stepIndexRef.current, steps);
    }
  };

  const pausePlayback = () => {
    const idx = stepIndexRef.current;
    const steps = timelineRef.current;
    if (idx > 0 && idx <= steps.length) {
      pausedOffsetSecRef.current = steps[idx - 1].timeSec;
    }
    clearScheduledEvents();
    if (samplerRef.current) {
      samplerRef.current.releaseAll();
    }
    setIsPlaying(false);
    setIsPaused(true);
  };

  const stopPlayback = () => {
    clearScheduledEvents();
    if (samplerRef.current) {
      samplerRef.current.releaseAll();
    }
    const cursor = osmdRef.current?.cursor;
    if (cursor) {
      cursor.reset();
      cursor.hide();
    }
    stepIndexRef.current = 0;
    pausedOffsetSecRef.current = 0;
    setPlayProgress({ current: 0, total: timelineRef.current.length });
    setIsPlaying(false);
    setIsPaused(false);
  };

  const handleStatusBarClick = async (e: React.MouseEvent<HTMLDivElement>) => {
    const steps = timelineRef.current;
    const cursor = osmdRef.current?.cursor;
    if (!steps.length || !cursor) return;

    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const targetIdx = Math.min(steps.length - 1, Math.floor(ratio * steps.length));

    clearScheduledEvents();
    if (samplerRef.current) {
      samplerRef.current.releaseAll();
    }

    const vTarget = steps[targetIdx].visualStepIndex;
    cursor.reset();
    cursor.show();
    for (let i = 0; i < vTarget; i++) {
      if (!cursor.Iterator.EndReached) {
        cursor.next();
      }
    }

    stepIndexRef.current = targetIdx;
    pausedOffsetSecRef.current = steps[targetIdx].timeSec;
    setPlayProgress({ current: targetIdx, total: steps.length });

    await startPlaybackFromStep(targetIdx, steps);
  };

  const handleDownloadMusicXml = () => {
    if (!renderedXml) return;
    const blob = new Blob([renderedXml], {
      type: "application/vnd.recordare.musicxml+xml;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `smart_score_${detectedKey.replace(/\s+/g, "_")}.musicxml`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleDownloadMidi = async () => {
    const targetXml = audioXml || renderedXml;
    if (!targetXml) return;
    try {
      const formData = new FormData();
      formData.append("xml_data", targetXml);
      formData.append("bpm", String(tempo));
      const res = await fetch(`${API_BASE}/api/export/midi`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        alert("MIDI 파일 생성에 실패했습니다.");
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `smart_score_${detectedKey.replace(/\s+/g, "_")}_${tempo}bpm.mid`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error("MIDI 다운로드 오류:", err);
      alert("MIDI 다운로드 중 오류가 발생했습니다.");
    }
  };

  const handlePrintScore = () => {
    const cursor = osmdRef.current?.cursor;
    if (cursor) {
      cursor.hide();
    }
    setTimeout(() => {
      window.print();
    }, 100);
  };

  const handleSheetTouchStart = (e: React.TouchEvent) => {
    touchStartYRef.current = e.touches[0].clientY;
  };

  const handleSheetTouchEnd = (e: React.TouchEvent) => {
    if (touchStartYRef.current === null) return;
    const deltaY = e.changedTouches[0].clientY - touchStartYRef.current;
    if (deltaY < -30) {
      setMobileSheetOpen(true);
    } else if (deltaY > 40) {
      setMobileSheetOpen(false);
    }
    touchStartYRef.current = null;
  };

  const uniqueChords = Array.from(new Set(measureChords.filter((c) => c.trim().length > 0)));
  const progressPercent =
    playProgress.total > 0 ? Math.min(100, Math.round((playProgress.current / playProgress.total) * 100)) : 0;

  return (
    <div className="min-h-screen bg-[#181818] text-slate-900 font-sans flex flex-col lg:flex-row">
      <style jsx global>{`
        .osmd-responsive-canvas svg {
          width: 100% !important;
          max-width: 100% !important;
          height: auto !important;
          display: block;
        }
        @media print {
          @page {
            size: A4 portrait;
            margin: 10mm 10mm;
          }
          html,
          body {
            width: 100% !important;
            height: auto !important;
            background: #ffffff !important;
            margin: 0 !important;
            padding: 0 !important;
            overflow: visible !important;
          }
          aside,
          .no-print {
            display: none !important;
          }
          main {
            width: 100% !important;
            max-width: 100% !important;
            margin: 0 !important;
            padding: 0 !important;
            display: block !important;
          }
          .score-print-area {
            width: 100% !important;
            max-width: 100% !important;
            border: none !important;
            box-shadow: none !important;
            padding: 0 !important;
            margin: 0 !important;
            overflow: visible !important;
          }
          .score-print-area svg {
            width: 100% !important;
            max-width: 100% !important;
            height: auto !important;
            display: block !important;
          }
          .score-print-area svg g[id^="Section"],
          .score-print-area .vf-measure {
            break-inside: avoid !important;
            page-break-inside: avoid !important;
          }
        }
      `}</style>

      {/* 좌측 메인 악보 캔버스 영역 */}
      <main className="flex-1 min-w-0 p-2 sm:p-4 lg:p-6 pb-36 lg:pb-6 flex flex-col gap-4 items-center">
        {showChords && (
          <section className="w-full max-w-[1040px] bg-white rounded-xl border border-teal-200 p-3 sm:p-4 shadow-sm flex flex-col gap-4 no-print">
            <div>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 mb-2">
                <h2 className="text-xs font-bold uppercase tracking-wider text-teal-700">
                  🎸 사용된 기타 코드 운지표 ({detectedKey} 기준)
                </h2>
                <span className="text-[11px] text-slate-400">
                  악보 위 코드 또는 아래 마디 버튼을 눌러 수정 가능
                </span>
              </div>
              <div className="flex flex-wrap gap-2 sm:gap-3">
                {uniqueChords.map((cName) => (
                  <GuitarChordDiagram key={cName} chordName={cName} />
                ))}
              </div>
            </div>

            <div className="border-t border-slate-100 pt-3">
              <span className="text-xs font-bold text-slate-600 block mb-2">
                마디별 코드 진행 (클릭하여 코드 변경):
              </span>
              <div className="flex flex-wrap gap-1.5 sm:gap-2">
                {measureChords.map((ch, idx) => (
                  <div key={idx} className="flex items-center">
                    {editingChordIdx === idx ? (
                      <div className="flex items-center gap-1 bg-teal-50 border border-teal-400 rounded-md px-1.5 py-0.5">
                        <span className="text-[10px] font-bold text-teal-700">{idx + 1}마디:</span>
                        <input
                          type="text"
                          value={editingChordVal}
                          onChange={(e) => setEditingChordVal(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") handleSaveEditedChord(idx);
                            if (e.key === "Escape") setEditingChordIdx(null);
                          }}
                          autoFocus
                          className="w-14 text-xs font-bold text-slate-900 bg-white border border-teal-300 rounded px-1 py-0.5 focus:outline-none"
                        />
                        <button
                          onClick={() => handleSaveEditedChord(idx)}
                          className="text-[10px] bg-teal-600 text-white px-1.5 py-0.5 rounded font-bold"
                        >
                          확인
                        </button>
                      </div>
                    ) : (
                      <button
                        onClick={() => {
                          setEditingChordIdx(idx);
                          setEditingChordVal(ch);
                        }}
                        className="px-2.5 py-1 text-xs font-bold bg-slate-100 hover:bg-teal-50 text-slate-800 hover:text-teal-800 border border-slate-200 hover:border-teal-300 rounded-md transition"
                      >
                        <span className="text-[10px] text-slate-400 mr-1">{idx + 1}</span>
                        {ch || "-"}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}

        {/* 반응형 악보 캔버스 (모바일 가로 100%, 인쇄 시 A4 규격) */}
        <div className="relative bg-white rounded-xl border border-black/40 shadow-2xl p-2 sm:p-6 lg:p-8 min-h-[60vh] lg:min-h-[1122px] w-full max-w-[1040px] score-print-area">
          {(loading || uploading) && (
            <div className="absolute inset-0 bg-white/85 backdrop-blur-[2px] flex items-center justify-center z-10 rounded-xl no-print px-4 text-center">
              {uploading ? (() => {
                const pct = Math.min(95, Math.round((1 - Math.exp(-uploadElapsed / 22)) * 96));
                const stepText =
                  uploadElapsed < 5
                    ? "1/3단계: 악보 이미지 최적화 및 AI 서버 전송 중..."
                    : uploadElapsed < 25
                    ? "2/3단계: AI 오선·음표·조표 정밀 인식 분석 중..."
                    : "3/3단계: 고화질 악보 데이터 조립 및 마무리 중...";
                const mm = String(Math.floor(uploadElapsed / 60)).padStart(2, "0");
                const ss = String(uploadElapsed % 60).padStart(2, "0");
                return (
                  <div className="w-full max-w-sm bg-[#181818] border border-white/10 shadow-2xl rounded-2xl p-5 space-y-3 text-left">
                    <div className="flex items-center justify-between text-xs font-bold text-[#1ED760]">
                      <span className="flex items-center gap-2">
                        <span className="w-2 h-2 rounded-full bg-[#1ED760] animate-pulse" />
                        AI 악보 변환 진행 중
                      </span>
                      <span className="tabular-nums">{pct}% ({mm}:{ss})</span>
                    </div>
                    <div className="w-full h-2 bg-[#2A2A2A] rounded-full overflow-hidden">
                      <div
                        className="h-full bg-[#1ED760] rounded-full transition-all duration-700 ease-out"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    <p className="text-xs font-medium text-[#E5E5E5]">{stepText}</p>
                    <p className="text-[11px] text-neutral-400">
                      보통 15~35초 소요됩니다 (첫 실행 또는 고해상도 악보는 최대 1분)
                    </p>
                  </div>
                );
              })() : (
                <div className="bg-[#181818] border border-white/10 shadow-xl rounded-xl px-4 py-3 flex items-center gap-2.5">
                  <span className="w-2 h-2 rounded-full bg-[#1ED760] animate-pulse" />
                  <span className="text-xs font-semibold text-[#E5E5E5]">
                    악보 및 반주를 계산 중입니다...
                  </span>
                </div>
              )}
            </div>
          )}
          <div ref={containerRef} className="w-full max-w-[980px] mx-auto osmd-responsive-canvas" />

          {inlineChordPopup && (
            <div
              style={{
                position: "fixed",
                left: `${Math.max(16, Math.min(window.innerWidth - 230, inlineChordPopup.x - window.scrollX - 20))}px`,
                top: `${Math.max(24, inlineChordPopup.y - window.scrollY)}px`,
              }}
              className="z-50 flex items-center gap-1.5 bg-white border-2 border-indigo-600 rounded-lg px-2.5 py-1.5 shadow-xl no-print"
              onClick={(e) => e.stopPropagation()}
            >
              <span className="text-xs font-extrabold text-indigo-700">
                {inlineChordPopup.idx + 1}마디:
              </span>
              <input
                type="text"
                value={inlineChordPopup.val}
                onChange={(e) =>
                  setInlineChordPopup({ ...inlineChordPopup, val: e.target.value })
                }
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    const updated = [...measureChords];
                    updated[inlineChordPopup.idx] =
                      inlineChordPopup.val.trim() || updated[inlineChordPopup.idx];
                    setMeasureChords(updated);
                    setInlineChordPopup(null);
                    applyScoreChanges(
                      semitones,
                      solfegeMode,
                      isSatb,
                      sopOctaveUp,
                      activeParts,
                      true,
                      updated,
                      accompanimentStyle,
                      showAccompaniment
                    );
                  }
                  if (e.key === "Escape") setInlineChordPopup(null);
                }}
                autoFocus
                className="w-16 text-sm font-bold text-slate-900 bg-slate-50 border border-indigo-300 rounded px-1.5 py-0.5 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <button
                onClick={() => {
                  const updated = [...measureChords];
                  updated[inlineChordPopup.idx] =
                    inlineChordPopup.val.trim() || updated[inlineChordPopup.idx];
                  setMeasureChords(updated);
                  setInlineChordPopup(null);
                  applyScoreChanges(
                    semitones,
                    solfegeMode,
                    isSatb,
                    sopOctaveUp,
                    activeParts,
                    true,
                    updated,
                    accompanimentStyle,
                    showAccompaniment
                  );
                }}
                className="text-xs bg-indigo-600 hover:bg-indigo-700 text-white px-2 py-1 rounded font-bold"
              >
                적용
              </button>
              <button
                onClick={() => setInlineChordPopup(null)}
                className="text-xs text-slate-400 hover:text-slate-700 px-1 font-bold"
              >
                ✕
              </button>
            </div>
          )}
        </div>
      </main>

      {/* 모바일 바텀 시트 열렸을 때 배경 어둡게 처리 */}
      {mobileSheetOpen && (
        <div
          onClick={() => setMobileSheetOpen(false)}
          className="fixed inset-0 bg-black/60 z-30 lg:hidden no-print"
        />
      )}

      {/* 공용 숨김 파일 입력 */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.png,.jpg,.jpeg,.xml,.musicxml,.mxl,.mid,.midi"
        onChange={handleFileUpload}
        className="hidden"
      />

      {/* 우측(데스크톱) / 하단 플로팅 스와이프 시트(모바일) 컨트롤 패널 */}
      <aside
        onTouchStart={handleSheetTouchStart}
        onTouchEnd={handleSheetTouchEnd}
        className={`fixed bottom-0 left-0 right-0 lg:static w-full lg:w-[350px] shrink-0 bg-[#121212] text-[#FFFFFF] border-t lg:border-t-0 lg:border-l border-[#282828] rounded-t-2xl lg:rounded-none shadow-[0_-10px_30px_rgba(0,0,0,0.65)] lg:shadow-none lg:sticky lg:top-0 lg:h-screen z-40 no-print select-none transition-all duration-300 ease-out flex flex-col ${
          mobileSheetOpen ? "max-h-[84vh]" : "max-h-[120px] lg:max-h-none"
        }`}
      >
        {/* 모바일 전용 상단 드래그 핸들 & 컴팩트 플로팅 바 */}
        <div className="lg:hidden px-4 pt-2 pb-3 flex flex-col gap-2 shrink-0 bg-[#121212] rounded-t-2xl">
          <button
            type="button"
            onClick={() => setMobileSheetOpen((prev) => !prev)}
            className="w-full flex flex-col items-center justify-center gap-1 py-0.5 active:opacity-75"
          >
            <span className="w-10 h-1 rounded-full bg-[#4A4A4A]" />
            <span className="text-[10px] font-semibold text-[#A7A7A7]">
              {mobileSheetOpen ? "아래로 내려서 닫기 ▼" : "위로 쓸어올려 전체 기능 열기 ▲"}
            </span>
          </button>

          {isPlaying || isPaused ? (
            <div className="flex items-center justify-between gap-2.5 bg-[#181818] px-3 py-2 rounded-xl border border-[#282828]">
              <div className="flex items-center gap-2 shrink-0">
                {!isPlaying ? (
                  <button
                    onClick={startOrResumePlayback}
                    disabled={!pianoLoaded}
                    className="w-9 h-9 flex items-center justify-center rounded-full bg-white text-black active:scale-95 transition"
                  >
                    <svg className="w-4 h-4 fill-current translate-x-[1px]" viewBox="0 0 24 24">
                      <polygon points="6 4 20 12 6 20 6 4" />
                    </svg>
                  </button>
                ) : (
                  <button
                    onClick={pausePlayback}
                    className="w-9 h-9 flex items-center justify-center rounded-full bg-[#1ED760] text-black active:scale-95 transition"
                  >
                    <svg className="w-4 h-4 fill-current" viewBox="0 0 24 24">
                      <rect x="6" y="5" width="4" height="14" rx="1" />
                      <rect x="14" y="5" width="4" height="14" rx="1" />
                    </svg>
                  </button>
                )}

                <button
                  onClick={stopPlayback}
                  className="w-8 h-8 flex items-center justify-center rounded-full bg-[#242424] text-[#B3B3B3] active:scale-95 transition"
                >
                  <svg className="w-3.5 h-3.5 fill-current" viewBox="0 0 24 24">
                    <rect x="6" y="6" width="12" height="12" rx="1.5" />
                  </svg>
                </button>
              </div>

              <div className="flex-1 min-w-0 flex flex-col gap-1">
                <div className="flex items-center justify-between text-[10px] font-bold">
                  <span className="text-[#1ED760]">{isPlaying ? "● 재생 중" : "❚❚ 일시정지"}</span>
                  <span className="text-[#A7A7A7] tabular-nums">
                    BPM {tempo} · {progressPercent}%
                  </span>
                </div>
                <div
                  onClick={handleStatusBarClick}
                  className="w-full h-1.5 bg-[#333333] rounded-full overflow-hidden cursor-pointer"
                >
                  <div
                    className="h-full bg-[#1ED760] rounded-full transition-all duration-150"
                    style={{ width: `${progressPercent}%` }}
                  />
                </div>
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="w-2 h-2 rounded-full bg-[#1ED760] shrink-0" />
                <span className="text-xs font-extrabold text-white truncate">
                  {detectedKey} ({semitones >= 0 ? `+${semitones}` : semitones})
                </span>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  onClick={startOrResumePlayback}
                  disabled={!pianoLoaded}
                  title="재생"
                  className="w-9 h-9 flex items-center justify-center rounded-full bg-white text-black active:scale-95 transition disabled:opacity-35"
                >
                  <svg className="w-3.5 h-3.5 fill-current translate-x-[1px]" viewBox="0 0 24 24">
                    <polygon points="6 4 20 12 6 20 6 4" />
                  </svg>
                </button>

                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploading}
                  className="py-2 px-3.5 rounded-full text-xs font-extrabold bg-[#1ED760] hover:bg-[#1fdf64] active:scale-[0.98] text-black transition disabled:opacity-40 flex items-center gap-1.5"
                >
                  <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={2.2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z" />
                  </svg>
                  <span>{uploading ? "변환 중..." : "악보 불러오기"}</span>
                </button>
              </div>
            </div>
          )}
        </div>

        {/* 전체 컨트롤 영역 */}
        <div
          className={`p-4 pt-1 lg:pt-4 flex flex-col gap-3 overflow-y-auto ${
            mobileSheetOpen ? "block" : "hidden lg:flex"
          }`}
        >
          <div className="hidden lg:block pb-3 border-b border-[#282828]">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-[#1ED760]" />
                <h1 className="text-sm font-extrabold tracking-tight text-white">
                  AI Smart Score Studio
                </h1>
              </div>
              <span className="px-2.5 py-0.5 text-[11px] font-bold bg-[#242424] text-[#1ED760] rounded-full">
                {detectedKey} ({semitones >= 0 ? `+${semitones}` : semitones})
              </span>
            </div>
            {!pianoLoaded && (
              <p className="text-[11px] text-[#A7A7A7] font-medium animate-pulse mt-1.5">
                그랜드 피아노 음원 로딩 중...
              </p>
            )}
            {uploadStatus && (
              <p className="text-[11px] text-white font-medium bg-[#242424] px-3 py-1.5 rounded-md mt-2 truncate border-l-2 border-[#1ED760]">
                {uploadStatus}
              </p>
            )}
          </div>

          <div className="bg-[#181818] p-3.5 rounded-lg flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <button
                onClick={() => fileInputRef.current?.click()}
                disabled={uploading}
                className="flex-1 py-2 px-3 rounded-full text-xs font-extrabold bg-[#1ED760] hover:bg-[#1fdf64] active:scale-[0.98] text-black transition disabled:opacity-40 flex items-center justify-center gap-1.5"
              >
                <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={2.2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z" />
                </svg>
                <span>{uploading ? "변환 중..." : "악보 불러오기"}</span>
              </button>

              <button
                onClick={handleResetToOriginal}
                disabled={!rawXml || loading || uploading}
                title="불러온 최초 원본 상태로 되돌립니다"
                className="py-2 px-3.5 rounded-full text-xs font-bold bg-[#242424] hover:bg-[#323232] text-white transition disabled:opacity-35 flex items-center justify-center gap-1.5"
              >
                <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                </svg>
                <span>초기화</span>
              </button>
            </div>

            <div className="grid grid-cols-3 gap-1.5 pt-1">
              <button
                onClick={handlePrintScore}
                disabled={!renderedXml}
                className="py-1.5 px-2 rounded-md text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white transition disabled:opacity-35 flex items-center justify-center gap-1.5"
              >
                <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={1.8}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 9V2h12v7M6 18H4a2 2 0 01-2-2v-5a2 2 0 012-2h16a2 2 0 012 2v5a2 2 0 01-2 2h-2M6 14h12v8H6v-8z" />
                </svg>
                <span>인쇄</span>
              </button>

              <button
                onClick={handleDownloadMusicXml}
                disabled={!renderedXml}
                className="py-1.5 px-2 rounded-md text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white transition disabled:opacity-35 flex items-center justify-center gap-1.5"
              >
                <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={1.8}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                </svg>
                <span>XML</span>
              </button>

              <button
                onClick={handleDownloadMidi}
                disabled={!renderedXml}
                className="py-1.5 px-2 rounded-md text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white transition disabled:opacity-35 flex items-center justify-center gap-1.5"
              >
                <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={1.8}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 19V6l12-3v13M9 19c0 1.105-1.343 2-3 2s-3-.895-3-2 1.343-2 3-2 3 .895 3 2zm12-3c0 1.105-1.343 2-3 2s-3-.895-3-2 1.343-2 3-2 3 .895 3 2z" />
                </svg>
                <span>MIDI</span>
              </button>
            </div>
          </div>

          <div className="bg-[#181818] p-3.5 rounded-lg flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {!isPlaying ? (
                  <button
                    onClick={startOrResumePlayback}
                    disabled={!pianoLoaded}
                    title={isPaused ? "이어듣기 (Space)" : "재생 (Space)"}
                    aria-label={isPaused ? "이어듣기" : "재생"}
                    className="w-10 h-10 flex items-center justify-center rounded-full bg-white hover:scale-105 active:scale-95 text-black transition disabled:opacity-35"
                  >
                    <svg className="w-4 h-4 fill-current translate-x-[1px]" viewBox="0 0 24 24">
                      <polygon points="6 4 20 12 6 20 6 4" />
                    </svg>
                  </button>
                ) : (
                  <button
                    onClick={pausePlayback}
                    title="일시정지 (Space)"
                    aria-label="일시정지"
                    className="w-10 h-10 flex items-center justify-center rounded-full bg-[#1ED760] hover:scale-105 active:scale-95 text-black transition"
                  >
                    <svg className="w-4 h-4 fill-current" viewBox="0 0 24 24">
                      <rect x="6" y="5" width="4" height="14" rx="1" />
                      <rect x="14" y="5" width="4" height="14" rx="1" />
                    </svg>
                  </button>
                )}

                <button
                  onClick={stopPlayback}
                  disabled={!isPlaying && !isPaused && playProgress.current === 0}
                  title="처음으로 정지"
                  aria-label="처음으로 정지"
                  className="w-9 h-9 flex items-center justify-center rounded-full bg-[#242424] hover:bg-[#323232] text-[#B3B3B3] hover:text-white transition disabled:opacity-30 disabled:cursor-not-allowed"
                >
                  <svg className="w-3.5 h-3.5 fill-current" viewBox="0 0 24 24">
                    <rect x="6" y="6" width="12" height="12" rx="1.5" />
                  </svg>
                </button>
              </div>

              <div className="flex items-center gap-2 text-xs bg-[#242424] px-3 py-1.5 rounded-full">
                <span className="font-bold tabular-nums w-14 text-white">BPM {tempo}</span>
                <input
                  type="range"
                  min={50}
                  max={180}
                  value={tempo}
                  onChange={(e) => setTempo(Number(e.target.value))}
                  className="w-20 accent-[#1ED760] cursor-pointer"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <div className="flex items-center justify-between text-[11px] font-semibold">
                <span className={isPlaying ? "text-[#1ED760]" : "text-[#A7A7A7]"}>
                  {isPlaying ? "● 재생 중" : isPaused ? "❚❚ 일시정지" : "음표 클릭 시 즉시 재생"}
                </span>
                <span className="tabular-nums text-[#A7A7A7]">
                  {playProgress.current} / {playProgress.total} ({progressPercent}%)
                </span>
              </div>
              <div
                onClick={handleStatusBarClick}
                title="클릭하여 재생 위치 이동"
                className="w-full h-1.5 bg-[#333333] rounded-full overflow-hidden cursor-pointer group"
              >
                <div
                  className="h-full bg-[#1ED760] group-hover:bg-[#1fdf64] rounded-full transition-all duration-150"
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
            </div>
          </div>

          <div className="bg-[#181818] p-3.5 rounded-lg flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-white">이조 (Transpose)</span>
              {semitones !== 0 && (
                <button
                  onClick={() => handleTranspose(-semitones)}
                  className="text-[11px] font-bold text-[#1ED760] hover:underline"
                >
                  원키 복귀
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                onClick={() => handleTranspose(-12)}
                className="py-1.5 text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white rounded-md transition"
              >
                -1 옥타브
              </button>
              <button
                onClick={() => handleTranspose(12)}
                className="py-1.5 text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white rounded-md transition"
              >
                +1 옥타브
              </button>
              <button
                onClick={() => handleTranspose(-1)}
                className="py-1.5 text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white rounded-md transition"
              >
                -1 반음
              </button>
              <button
                onClick={() => handleTranspose(1)}
                className="py-1.5 text-xs font-semibold bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white rounded-md transition"
              >
                +1 반음
              </button>
            </div>
            <button
              onClick={handleAltoSaxTranspose}
              className={`w-full py-2 text-xs font-bold rounded-full transition mt-0.5 ${
                semitones === -3
                  ? "bg-[#1ED760] text-black"
                  : "bg-[#242424] hover:bg-[#323232] text-[#E5E5E5] hover:text-white"
              }`}
            >
              알토 색소폰 (Eb 이조) {semitones === -3 ? "· ON" : ""}
            </button>
          </div>

          <div className="bg-[#181818] p-3.5 rounded-lg flex flex-col gap-2">
            <span className="text-xs font-bold text-white">계이름 표기</span>
            <div className="grid grid-cols-3 gap-1.5">
              {(
                [
                  { id: "none", label: "끔" },
                  { id: "movable", label: "이동도" },
                  { id: "fixed", label: "고정도" },
                ] as const
              ).map((item) => {
                const active = solfegeMode === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => handleSolfegeChange(item.id)}
                    className={`py-1.5 text-xs font-bold rounded-full transition ${
                      active
                        ? "bg-white text-black"
                        : "bg-[#242424] hover:bg-[#323232] text-[#A7A7A7] hover:text-white"
                    }`}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="bg-[#181818] p-3.5 rounded-lg flex flex-col gap-2">
            <span className="text-xs font-bold text-white">합창 편곡 (SATB)</span>
            <button
              onClick={handleSatbToggle}
              className={`w-full py-2 text-xs font-bold rounded-full transition ${
                isSatb
                  ? "bg-[#1ED760] text-black"
                  : "bg-[#242424] hover:bg-[#323232] text-white"
              }`}
            >
              {isSatb ? "4부(SATB) · ON" : "4부(SATB) 생성"}
            </button>

            {isSatb && (
              <div className="flex flex-col gap-2 pt-1">
                <button
                  onClick={handleSopOctaveToggle}
                  className={`w-full py-1.5 text-xs font-semibold rounded-md transition ${
                    sopOctaveUp
                      ? "bg-[#2E2E2E] text-white border border-[#484848]"
                      : "bg-[#242424] text-[#A7A7A7] hover:text-white"
                  }`}
                >
                  {sopOctaveUp ? "Soprano: +1옥타브 높임" : "Soprano: 원음높이"}
                </button>
                <div className="grid grid-cols-4 gap-1.5">
                  {ALL_PARTS.map((part) => {
                    const active = activeParts.includes(part);
                    return (
                      <button
                        key={part}
                        onClick={() => handleTogglePart(part)}
                        className={`py-1.5 text-xs font-bold rounded-md transition ${
                          active
                            ? "bg-white text-black"
                            : "bg-[#242424] text-[#6A6A6A] line-through"
                        }`}
                      >
                        {part}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          <div className="bg-[#181818] p-3.5 rounded-lg flex flex-col gap-2 pb-6 lg:pb-3.5">
            <span className="text-xs font-bold text-white">자동 반주 & 코드</span>
            <div className="flex flex-col gap-1.5">
              {(
                [
                  { id: "none", label: "반주 끔" },
                  { id: "arpeggio", label: "발라드 아르페지오" },
                  { id: "chord", label: "코드 스트로크" },
                ] as const
              ).map((st) => {
                const active = accompanimentStyle === st.id;
                return (
                  <button
                    key={st.id}
                    onClick={() => handleAccompanimentStyleChange(st.id)}
                    className={`w-full py-2 px-3.5 text-left text-xs font-bold rounded-md transition flex items-center justify-between ${
                      active
                        ? "bg-[#282828] text-[#1ED760]"
                        : "bg-[#242424] hover:bg-[#2E2E2E] text-[#E5E5E5] hover:text-white"
                    }`}
                  >
                    <span>{st.label}</span>
                    {active && <span className="w-2 h-2 rounded-full bg-[#1ED760]" />}
                  </button>
                );
              })}
            </div>

            {accompanimentStyle !== "none" && (
              <button
                onClick={handleToggleShowAccompaniment}
                className={`w-full py-1.5 text-xs font-semibold rounded-md transition flex items-center justify-center gap-1.5 ${
                  showAccompaniment
                    ? "bg-[#2E2E2E] text-white"
                    : "bg-[#242424] text-[#A7A7A7] hover:text-white"
                }`}
              >
                <svg className="w-3.5 h-3.5 stroke-current" fill="none" viewBox="0 0 24 24" strokeWidth={1.8}>
                  {showAccompaniment ? (
                    <>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                      <path strokeLinecap="round" strokeLinejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                    </>
                  ) : (
                    <path strokeLinecap="round" strokeLinejoin="round" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                  )}
                </svg>
                <span>{showAccompaniment ? "반주 악보 표시 중" : "반주 악보 숨김 (소리만)"}</span>
              </button>
            )}

            <button
              onClick={handleToggleChords}
              className={`w-full py-2 mt-1 text-xs font-bold rounded-full transition ${
                showChords
                  ? "bg-[#1ED760] text-black"
                  : "bg-[#242424] hover:bg-[#323232] text-white"
              }`}
            >
              {showChords ? "기타 코드 & 운지표 · ON" : "기타 코드 & 운지표 보기"}
            </button>
          </div>
        </div>
      </aside>
    </div>
  );
}
