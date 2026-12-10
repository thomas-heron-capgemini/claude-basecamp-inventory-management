<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.subtitle') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-label">{{ t('restocking.budgetLabel') }}</div>
        <div class="budget-figure">{{ formatUsd(budget) }}</div>
        <input
          class="budget-slider"
          type="range"
          min="0"
          :max="maxBudget"
          step="50"
          v-model.number="budget"
          :disabled="maxBudget === 0"
          :aria-label="t('restocking.budgetLabel')"
        />
        <div class="slider-labels">
          <span>{{ t('restocking.budgetMin') }}: {{ formatUsd(0) }}</span>
          <span>{{ t('restocking.budgetMax') }}: {{ formatUsd(maxBudget) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.summary.budget') }}</div>
          <div class="stat-value">{{ formatUsd(budget) }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.summary.committed') }}</div>
          <div class="stat-value">{{ formatUsd(committed) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.summary.remaining') }}</div>
          <div class="stat-value">{{ formatUsd(remaining) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.summary.leadTime') }}</div>
          <div class="stat-value lead-time-value">{{ t('restocking.summary.leadTimeOnSubmit') }}</div>
        </div>
      </div>

      <div v-if="confirmation" class="message message-success" role="status">
        <strong>{{ t('restocking.confirmation.title') }}</strong>
        <div class="confirmation-details">
          <span>{{ t('restocking.confirmation.orderId') }}: <strong>{{ confirmation.id }}</strong></span>
          <span>{{ t('restocking.confirmation.total') }}: <strong>{{ formatUsd(confirmation.total_value) }}</strong></span>
          <span>{{ t('restocking.confirmation.leadTime') }}: <strong>{{ t('restocking.confirmation.days', { count: confirmation.lead_time_days }) }}</strong></span>
          <span>{{ t('restocking.confirmation.expectedDelivery') }}: <strong>{{ formatDate(confirmation.expected_delivery) }}</strong></span>
        </div>
        <router-link to="/orders" class="confirmation-link">{{ t('restocking.confirmation.viewInOrders') }}</router-link>
      </div>

      <div v-if="submitError" class="message message-error" role="alert">{{ submitError }}</div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendedTitle') }} ({{ recommendations.length }})</h3>
          <button
            type="button"
            class="place-order-btn"
            :disabled="recommendations.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="shortfalls.length === 0" class="empty-state">{{ t('restocking.noShortfalls') }}</div>
        <div v-else-if="recommendations.length === 0" class="empty-state">{{ t('restocking.emptyState') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.itemName') }}</th>
                <th>{{ t('restocking.table.category') }}</th>
                <th class="num">{{ t('restocking.table.forecastDemand') }}</th>
                <th class="num">{{ t('restocking.table.currentStock') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rec in recommendations" :key="rec.sku">
                <td><strong>{{ rec.sku }}</strong></td>
                <td>{{ rec.name }}</td>
                <td>{{ rec.category }}</td>
                <td class="num">{{ rec.forecasted_demand.toLocaleString() }}</td>
                <td class="num">{{ rec.current_stock.toLocaleString() }}</td>
                <td class="num"><strong>{{ rec.quantity.toLocaleString() }}</strong></td>
                <td class="num">{{ formatUsd(rec.unit_cost) }}</td>
                <td class="num"><strong>{{ formatUsd(rec.line_total) }}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>

        <p v-if="notAffordableCount > 0" class="muted-note">
          {{ t('restocking.notAffordable', { count: notAffordableCount }) }}
        </p>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentLocale } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const submitting = ref(false)
    const submitError = ref(null)
    const confirmation = ref(null)

    // Items whose forecast demand exceeds current stock. Items without a
    // unit cost cannot be priced, so they are excluded.
    const shortfalls = computed(() => {
      return forecasts.value
        .map(f => {
          const need = Math.max(0, f.forecasted_demand - f.current_stock)
          return {
            sku: f.item_sku,
            name: f.item_name,
            category: f.category,
            forecasted_demand: f.forecasted_demand,
            current_stock: f.current_stock,
            unit_cost: f.unit_cost,
            quantity: need,
            line_total: need * f.unit_cost
          }
        })
        .filter(item => item.quantity > 0 && item.unit_cost > 0)
    })

    // Slider upper bound: cost of covering every shortfall, rounded up to the
    // slider step (50) so the maximum position always affords everything.
    const maxBudget = computed(() => {
      const total = shortfalls.value.reduce((sum, item) => sum + item.line_total, 0)
      return Math.ceil(total / 50) * 50
    })

    // Shortfall-priority greedy selection. Largest need first (ties by SKU).
    // An item that does not fit the remaining budget is SKIPPED, not a stop
    // condition: later (smaller or cheaper) items may still fit. Items are
    // always taken at their full need, never partially.
    const recommendations = computed(() => {
      const sorted = [...shortfalls.value].sort((a, b) => {
        if (b.quantity !== a.quantity) return b.quantity - a.quantity
        return a.sku.localeCompare(b.sku)
      })

      let remainingBudget = budget.value
      const picked = []
      for (const item of sorted) {
        if (item.line_total <= remainingBudget) {
          picked.push(item)
          remainingBudget -= item.line_total
        }
        // else: skip and keep iterating
      }
      return picked
    })

    const committed = computed(() => recommendations.value.reduce((sum, r) => sum + r.line_total, 0))
    const remaining = computed(() => budget.value - committed.value)
    const notAffordableCount = computed(() => shortfalls.value.length - recommendations.value.length)

    const formatUsd = (value) => '$' + Number(value || 0).toLocaleString()

    const formatDate = (dateString) => {
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return ''
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return date.toLocaleDateString(locale, { year: 'numeric', month: 'short', day: 'numeric' })
    }

    const loadData = async () => {
      try {
        loading.value = true
        error.value = null
        forecasts.value = await api.getDemandForecasts()
      } catch (err) {
        error.value = t('restocking.loadError') + err.message
      } finally {
        loading.value = false
      }
    }

    // Starting a new selection clears any previous confirmation/error
    watch(budget, () => {
      submitError.value = null
    })

    const placeOrder = async () => {
      if (recommendations.value.length === 0 || submitting.value) return
      submitting.value = true
      submitError.value = null
      confirmation.value = null
      try {
        // Only SKU and quantity are sent; the server recomputes prices itself.
        confirmation.value = await api.createRestockingOrder({
          budget: budget.value,
          items: recommendations.value.map(r => ({ sku: r.sku, quantity: r.quantity }))
        })
        budget.value = 0
      } catch (err) {
        // Keep budget and selection so the user can adjust and retry
        submitError.value = err.response?.data?.detail || t('restocking.submitError')
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadData)

    return {
      t,
      loading,
      error,
      budget,
      maxBudget,
      shortfalls,
      recommendations,
      committed,
      remaining,
      notAffordableCount,
      submitting,
      submitError,
      confirmation,
      formatUsd,
      formatDate,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.5rem;
  margin-bottom: 1.5rem;
}

.budget-label {
  font-size: 0.875rem;
  color: #64748b;
  font-weight: 500;
}

.budget-figure {
  font-size: 2.5rem;
  font-weight: 700;
  color: #0f172a;
  margin: 0.25rem 0 1rem;
}

.budget-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 8px;
  border-radius: 4px;
  background: #e2e8f0;
  outline: none;
}

.budget-slider::-webkit-slider-runnable-track {
  height: 8px;
  border-radius: 4px;
  background: #e2e8f0;
}

.budget-slider::-moz-range-track {
  height: 8px;
  border-radius: 4px;
  background: #e2e8f0;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 22px;
  height: 22px;
  margin-top: -7px;
  border-radius: 50%;
  background: #3b82f6;
  border: 2px solid white;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

.budget-slider::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #3b82f6;
  border: 2px solid white;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

.budget-slider:focus-visible::-webkit-slider-thumb {
  outline: 2px solid #0f172a;
  outline-offset: 2px;
}

.budget-slider:focus-visible::-moz-range-thumb {
  outline: 2px solid #0f172a;
  outline-offset: 2px;
}

.budget-slider:disabled {
  opacity: 0.5;
}

.slider-labels {
  display: flex;
  justify-content: space-between;
  margin-top: 0.5rem;
  font-size: 0.813rem;
  color: #64748b;
}

.lead-time-value {
  font-size: 1rem;
  color: #64748b;
}

.num {
  text-align: right;
}

.place-order-btn {
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #2563eb;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
}

.muted-note {
  margin: 0;
  padding: 0.75rem 1rem;
  font-size: 0.813rem;
  color: #64748b;
}

.message {
  padding: 1rem 1.25rem;
  border-radius: 8px;
  margin-bottom: 1.5rem;
  border: 1px solid;
}

.message-success {
  background: #f0fdf4;
  border-color: #86efac;
  color: #166534;
}

.message-error {
  background: #fef2f2;
  border-color: #fca5a5;
  color: #991b1b;
}

.confirmation-details {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1.5rem;
  margin: 0.5rem 0;
  font-size: 0.875rem;
}

.confirmation-link {
  color: #166534;
  font-weight: 600;
  text-decoration: underline;
}
</style>
