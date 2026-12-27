<template>
  <svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
       stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>

<script>
const paths = {
  close: 'M6 6l12 12M6 18 18 6',
  menu: 'M3 5h18M3 12h18M3 19h18',
  building: 'M3 21h18M5 21V4h14v17M9 8h1m4 0h1m-6 4h1m4 0h1m-5 9v-5h4v5',
  costs: 'M4 3h16v18l-3-2-2 2-3-2-3 2-2-2-3 2zM8 8h8m-8 4h8m-8 4h3',
  phone: 'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2ZM10 5h4M11 19h2',
  wifi: 'M2 8q10-8 20 0M5 12q7-6 14 0m-11 4q4-3 8 0m-4 4h.01',
  find: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0Zm-2.2 5.3L21 21',
  timeline: 'M12 21a9 9 0 1 0-8.6-11.6M3 4v6h6M3.3 14.4l.1.1M5 18l.1.1M8 20l.1.1M12 7v5l3 2',
  microplants: 'M12 21v-7C12 6 16 3 22 3c0 6-3 10-10 10M12 17C12 10 8 7 2 7c0 6 4 9 10 9M6 21h12',
  documents: 'M6 3h9l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm8 0v6h6M8 13h8m-8 4h5',
  assays: 'M8 3h8m-6 0v6l-6 9a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3l-6-9V3M7 14c4-3 6 3 10 0M11 17h.1',
  equipment: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM3 10h18M8 3v4m8-4v4M8 15l3 3 5-5',
  natcenter: 'M3 9l9-6 9 6H3Zm3 3v6m4-6v6m4-6v6m4-6v6M3 21h18',
  electrophoresis: 'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM7 9h2m5 0h3m-9 4h6m-7 3h3m5 0h2',
  dna_extraction: 'M3 14c8-1 6-10 18-11M3 21c1-12 10-10 11-18M10 21c8-1 10-4 11-11M5 15l4 4m-1-8 5 5m-2-8 5 5m-1-8 4 4',
  samples: 'M3 4h7M4 4v13a2.5 2.5 0 0 0 5 0V4M4 10h5m5-6h7m-6 0v13a2.5 2.5 0 0 0 5 0V4m-5 9h5',
  warehouse: 'M3 7l9-5 9 5v10l-9 5-9-5V7Zm0 0 9 5 9-5m-9 5v10M8 5l8 5',
  solutions: 'M12 2C10 6 5 10 5 14a7 7 0 1 0 14 0c0-4-5-8-7-12ZM9 14q0 3 3 3',
  worklog: 'M10 6h11M10 12h11m-11 6h11M3 5l2 2 2-3M3 12l2 2 2-3m-4 7 2 2 2-3',
  knowledge: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  people: 'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM2 20q0-6 7-6t7 6M16 4q6 3 0 7m2 3q4 1 4 6',
  settings: 'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm6 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm-6 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  chart: 'M4 20v-7h3v7zm7 0V4h3v16zm7 0V9h3v11z',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 6v6l4 2',
  pie: 'M10 3A9 9 0 1 0 21 14H10V3Zm4-1a9 9 0 0 1 8 8h-8Z',
  goal: 'M14 3a9 9 0 1 0 7 7m-6 2a3 3 0 1 1-3-3m0 3 6-6h3l1-4-4 1v3',
  logout: 'M10 4H5v16h5m5-13 5 5-5 5m-6-5h11',
}
export default { props: { name: { type: String, required: true } }, setup: () => ({ paths }) }
</script>

<style>
.ui-icon { width: 18px; height: 18px; flex: none; vertical-align: middle; }
</style>
