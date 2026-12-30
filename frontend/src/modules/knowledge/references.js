const root = 'https://apgena.ru/baza/agaroznyj-jelektroforez/'

// Краткие аннотации работают без доступа в интернет. Ссылки открываются вручную.
export const references = [
  {
    title: 'История агарозного гель-электрофореза',
    summary: 'Как электрофорез стал методом исследования ДНК.',
    content: 'В 1960-х Вин Торн исследовал разделение молекул ДНК, различающихся размером и формой. Следующая глава этой истории связана с работами Кэтлин Данны и Дэниела Натанса в начале 1970-х.',
    path: '1-vvedenie-v-agaroznyj-gel-jelektroforez/istorija-izobretenija-agaroznogo-gel-jelektroforeza/'
  },
  {
    title: 'Как менялась визуализация ДНК и РНК',
    summary: 'Обзор истории оборудования для регистрации изображений гелей.',
    content: 'В обзоре собраны иллюстрации и описания приборов разных поколений. Они показывают, как менялись способы регистрации сигнала и представления результатов с 1960-х годов.',
    path: '4-vizualizacija-rezultatov/1-4-1/1-4-1-1/'
  },
  {
    title: 'Синий свет и история красителей',
    summary: 'Развитие технологий гель-документации.',
    content: 'В статье описано, как появление новых красителей было связано с распространением коммерческих систем визуализации на основе синего света.',
    path: '4-vizualizacija-rezultatov/1-4-1/1-4-1-5/'
  }
].map(item => ({
  ...item, id: 'apgena/' + item.path, category: 'electrophoresis', category_label: 'Гель-электрофорез',
  kind: 'reference', kind_label: 'Обзор', author: 'APGENA GENOMICA',
  external: true, is_verified: false, link: new URL(root + item.path)
}))
