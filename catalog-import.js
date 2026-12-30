/* Shared product upload dialog for the merchant app and owner dashboard. */
window.openCatalogFileImport = function ({request, merchants = [], merchantId, afterImport, sectionsOnly=false}) {
  document.querySelector('.catalog-file-import')?.remove();
  const dialog = document.createElement('dialog');
  dialog.className = 'catalog-file-import';
  dialog.dir = 'rtl';
  dialog.setAttribute('aria-label', sectionsOnly?'تصنيف المنتجات من Excel':'إضافة منتجات من ملف');
  dialog.innerHTML = `
    <div class="catalog-import-heading">
      <h2>${sectionsOnly?'تصنيف المنتجات من Excel':'إضافة منتجات من ملف'}</h2>
      <button type="button" class="secondary" data-close>إغلاق</button>
    </div>
    <form>
      <label data-shop hidden>المحل<select name="shop" disabled></select></label>
      <label>ملف المنتجات
        <input name="file" type="file" required accept=".xlsx,.xls,.pdf,application/pdf,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet">
      </label>
      ${sectionsOnly?'<p class="muted">ارفع Excel فيه عمود «اسم المنتج» وعمود «القسم داخل المتجر». سيتم تعديل الأقسام فقط، دون تغيير الأسعار أو المخزون أو الصور أو إضافة منتجات جديدة.</p>':`<p class="muted">Excel أو PDF فيه جدول بنص قابل للتحديد، حتى ٥ ميجابايت. في Excel حط المنتجات في أول ورقة.</p>
      <details><summary>الأعمدة المطلوبة</summary>
        <p>اكتب «اسم المنتج» و«السعر». ممكن تضيف «المخزون» و«وحدة البيع» (قطعة أو كيلو) و«زيادة الوزن بالجرام» و«رابط الصورة» (رابط صورة مباشر من مصدر الكتالوج المدعوم).</p>
        <p>لو الوحدة كيلو، اكتب سعر الكيلو والمخزون بالكيلو. لو سيبت زيادة الوزن فاضية، العميل يقدر يكتب الوزن بالجرام. المنتجات من غير مخزون كافي تُحفظ مخفية.</p>
      </details>`}
      <button type="submit" data-preview>معاينة الملف</button>
      <div data-status role="status" aria-live="polite"></div>
      <div data-table></div>
      <button type="button" data-confirm hidden>${sectionsOnly?'تأكيد التصنيف':'تأكيد الإضافة والتحديث'}</button>
    </form>`;
  const form = dialog.querySelector('form');
  const shop = form.elements.shop;
  if (merchants.length) {
    for (const merchant of merchants) shop.add(new Option(merchant.name, merchant.id));
    if (merchantId != null) shop.value = String(merchantId);
    shop.disabled = false;
    shop.parentElement.hidden = false;
  }
  const file = form.elements.file;
  const status = dialog.querySelector('[data-status]');
  const tableBox = dialog.querySelector('[data-table]');
  const preview = dialog.querySelector('[data-preview]');
  const confirm = dialog.querySelector('[data-confirm]');
  const close = dialog.querySelector('[data-close]');
  let pending = null;
  let busy = false;

  function setBusy(value) {
    busy = value;
    preview.disabled = value;
    confirm.disabled = value;
    close.disabled = value;
    file.disabled = value;
    shop.disabled = value || !merchants.length;
  }

  function clearPreview() {
    pending = null;
    confirm.hidden = true;
    tableBox.replaceChildren();
    status.textContent = '';
  }
  file.addEventListener('change', clearPreview);
  shop.addEventListener('change', clearPreview);
  close.onclick = () => dialog.close();
  dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
  dialog.addEventListener('close', () => dialog.remove(), {once: true});

  function renderPreview(result) {
    const number = new Intl.NumberFormat('ar-EG');
    const table = document.createElement('table');
    const headings = table.createTHead().insertRow();
    for (const label of (sectionsOnly?['المنتج','القسم الحالي','القسم الجديد','الحالة']:['الصورة', 'المنتج', 'السعر', 'المخزون', 'الحالة'])) {
      const cell = document.createElement('th');
      cell.scope = 'col';
      cell.textContent = label;
      headings.append(cell);
    }
    const body = table.createTBody();
    for (const product of result.sample) {
      const row = body.insertRow();
      if(sectionsOnly){
        for(const value of [product.name,product.previous_section||'غير مصنف',product.store_section,product.section_update?'تعديل القسم':'بدون تغيير'])row.insertCell().textContent=value;
        continue;
      }
      const photoCell = row.insertCell();
      if (product.image) {
        const photo = document.createElement('img');
        photo.alt = product.name;
        photo.width = 48;
        photo.height = 48;
        photo.style.objectFit = 'contain';
        photo.referrerPolicy = 'no-referrer';
        photo.src = product.image;
        photo.addEventListener('error', () => { photoCell.textContent = 'الصورة غير متاحة'; }, {once: true});
        photoCell.append(photo);
      } else {
        photoCell.textContent = '—';
      }
      const weighted = product.sale_step_grams > 0;
      const values = [product.name, number.format(product.price) + (weighted ? ' ج / كجم' : ' ج / قطعة'),
        number.format(product.stock) + (weighted ? ' كجم' : ' قطعة'),
        product.photo_update ? 'تحديث الصورة فقط' : product.duplicate ? 'موجود بالفعل' : product.active ? 'هيظهر للعميل' : 'هيتحفظ مخفي'];
      for (const value of values) row.insertCell().textContent = value;
    }
    tableBox.replaceChildren(table);
    if (result.total > result.sample.length) {
      const more = document.createElement('p');
      more.textContent = 'المعاينة بتعرض أول ' + number.format(result.sample.length) + ' منتج. الإضافة تشمل الدفعة كلها.';
      tableBox.append(more);
    }
    confirm.hidden = sectionsOnly?!result.section_updates:result.new === 0 && !result.photo_updates;
  }

  function summary(result) {
    if(sectionsOnly)return `${result.shop} · ${result.total} منتج مطابق · ${result.section_updates} تحديث قسم · ${result.skipped} بدون تغيير`;
    return `${result.shop} · ${result.published} ظاهر للعميل · ${result.hidden} مخفي · ${result.photo_updates || 0} تحديث صورة · ${result.skipped} موجود بالفعل`;
  }

  form.onsubmit = async event => {
    event.preventDefault();
    if (busy) return;
    clearPreview();
    const selected = file.files[0];
    if (!selected || !/\.(xlsx|xls|pdf)$/i.test(selected.name) || selected.size > 5000000) {
      status.textContent = 'اختار ملف Excel أو PDF حجمه حتى ٥ ميجابايت.';
      return;
    }
    const chosenShop = shop.value;
    if (merchants.length && !chosenShop) {
      status.textContent = 'اختار المحل الأول.';
      return;
    }
    setBusy(true);
    status.textContent = 'جارٍ قراءة الملف…';
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
        reader.onerror = reader.onabort = () => reject(Error('تعذر قراءة الملف من الجهاز.'));
        reader.readAsDataURL(selected);
      });
      const upload = {filename: selected.name, file: data, ...(sectionsOnly?{sections_only:true}:{}), ...(chosenShop ? {merchant_id: Number(chosenShop)} : {})};
      const result = await request('products/import-file', {...upload, action: 'preview'});
      pending = upload;
      status.textContent = (sectionsOnly?'جاهز للتصنيف · ':'جاهز للإضافة · ') + summary(result);
      renderPreview(result);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      setBusy(false);
    }
  };
  confirm.onclick = async () => {
    if (!pending || busy) return;
    setBusy(true);
    status.textContent = sectionsOnly?'جارٍ تصنيف المنتجات…':'جارٍ إضافة المنتجات…';
    try {
      const result = await request('products/import-file', {...pending, action: 'confirm'});
      clearPreview();
      form.reset();
      if (merchantId != null) shop.value = String(merchantId);
      status.textContent = sectionsOnly?'تم تحديث الأقسام فقط · '+summary(result):'تمت إضافة ' + result.new + ' منتج وتحديث ' + (result.photo_updates || 0) + ' صورة · ' + summary(result);
      Promise.resolve().then(afterImport).catch(() => {});
    } catch (error) {
      status.textContent = error.message;
    } finally {
      setBusy(false);
    }
  };
  document.body.append(dialog);
  dialog.showModal();
};
