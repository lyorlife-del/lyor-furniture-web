export function storefrontBuyEnabled() {
  return process.env.STOREFRONT_BUY_ENABLED === "true";
}

export function rentalEnquiryRecipient() {
  const address = process.env.RENTAL_ENQUIRY_EMAIL?.trim() ?? "";
  return /^[\w.+-]+@[a-z0-9.-]+\.[a-z]{2,}$/i.test(address) ? address : "";
}
