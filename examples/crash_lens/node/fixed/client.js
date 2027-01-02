function total(order) {
  return Array.isArray(order.items) ? order.items.length : 0;
}
console.log(total({ items: [] }));
