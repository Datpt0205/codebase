import type { ChatFormInput } from "@dw/ui";
import { fromPickerDay, toPickerDay } from "./dates";
import { formatQuantity, parsePositiveQuantity } from "./money";

/**
 * How a chat's form reads and shows what is typed: the
 * app's one date format and one number format, handed to `@dw/ui`'s frame,
 * which holds neither.
 */
export const CHAT_FORM_INPUT: ChatFormInput = {
  toDay: toPickerDay,
  fromDay: fromPickerDay,
  quantity: parsePositiveQuantity,
  showQuantity: formatQuantity,
};
