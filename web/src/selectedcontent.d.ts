// Thẻ <selectedcontent> của ô chọn kiểu mới (appearance: base-select) chưa có trong kiểu JSX của React
import 'react'

declare module 'react' {
  namespace JSX {
    interface IntrinsicElements {
      selectedcontent: React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement>
    }
  }
}
